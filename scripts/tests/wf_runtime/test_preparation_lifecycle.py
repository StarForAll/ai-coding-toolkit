"""准备通道的生命周期不变量（四轮审查：跨定义误释放 + 授权前不占写权）。

- `_end_preparation` 只在"持有的正是这份定义的 preparation 作用域"时释放写权；
  结束 A 的定义不能顺手放掉 B 的准备写权（那会让另一份准备失去单写者保护）。
- 缺授权在**取写权之前**拒绝：请求不成立时不该先占住写权（准备记录也没建立）。
"""

import json
import sys
import json
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import records, runs  # noqa: E402


class _Ctx:
    def __init__(self, root):
        self.root = str(root)

    def key(self):
        return "sess-test"

    def writer(self):
        return records.load_json(str(Path(self.root) / ".wf" / "writer.json"), {}) or {}


class _Args:
    def __init__(self, flags=(), values=None):
        self._flags = set(flags)
        self._values = dict(values or {})

    def flag(self, name):
        return name in self._flags

    def value(self, name):
        return self._values.get(name)


def _preparation(root, workflow_id="alpha"):
    return records.load_json(runs.preparation_path(str(root), workflow_id), None)


class EndPreparationScopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wf-prep-life-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".wf" / "preparations").mkdir(parents=True)
        (self.root / ".wf" / "user-workflows").mkdir(parents=True)
        # 定义已提交（干净）：收口只考作用域，不考处置
        (self.root / ".wf" / "user-workflows" / "alpha.md").write_text("# alpha\n", encoding="utf-8")
        records.write_json(runs.preparation_path(str(self.root), "alpha"), {
            "schema_version": 1, "id": "alpha", "session_key": "sess-test",
            "scope_paths": [".wf/user-workflows/alpha.md"],
            "authorization": {"source": "decision", "at": records.now_str(),
                              "scope_paths": [".wf/user-workflows/alpha.md"]},
            "validation": {"ok": True, "problems": []}, "ended_at": None,
        })
        self.writer_path = self.root / ".wf" / "writer.json"
        self.held = {"state": "held", "generation": 3,
                     "holder": {"kind": "session", "id": "sess-test",
                                "scope": {"object": {"kind": "preparation", "id": "beta"},
                                          "preparation": {"id": "beta",
                                                          "scope_paths": [".wf/user-workflows/beta.md"]}}}}
        records.write_json(str(self.writer_path), self.held)

    def _end(self, held_scope):
        holder = self.held["holder"]
        return runs._end_preparation(_Ctx(self.root), _Args(), "alpha",
                                     ".wf/user-workflows/alpha.md", self.held, holder, True,
                                     held_scope, _preparation(self.root))

    def test_retain_declaration_for_clean_path_is_refused(self):
        """声明 retain 但路径其实没未提交改动：声明与事实不符，不能静默忽略（自查 F6）。"""
        disposition = self.root / "clean-retain.json"
        disposition.write_text(json.dumps({"changes": [
            {"object": ".wf/user-workflows/alpha.md", "action": "retain",
             "risk": "x", "pending": ["y"], "by": "human (test)"}]}), encoding="utf-8")
        with self.assertRaises(runs.DefinitionError) as caught:
            runs._end_preparation(_Ctx(self.root), _Args(values={"--disposition": str(disposition)}),
                                  "alpha", ".wf/user-workflows/alpha.md", self.held,
                                  self.held["holder"], True, {"kind": "preparation", "id": "alpha"},
                                  _preparation(self.root))
        # 与"声明 commit/delete 却没落实"同一类：工作区事实未成立，统一用 WORKSPACE_UNRESOLVED
        self.assertEqual(caught.exception.code, "WF_WORKSPACE_UNRESOLVED")
        self.assertIn("retain", json.dumps(caught.exception.facts, ensure_ascii=False))

    def test_ending_another_definition_does_not_release_this_scope(self):
        payload = self._end({"kind": "preparation", "id": "beta"})
        facts = payload.get("facts") or {}
        self.assertFalse(facts.get("released"), facts)
        self.assertEqual(((facts.get("held_scope") or {}).get("id")), "beta")
        self.assertTrue((_preparation(self.root) or {}).get("ended_at"), "alpha 记录应已结束")
        writer = records.load_json(str(self.writer_path), {}) or {}
        self.assertEqual(writer.get("state"), "held", "beta 的准备写权被误释放")
        self.assertEqual((((writer.get("holder") or {}).get("scope") or {}).get("object") or {}).get("id"),
                         "beta")

    def test_ending_the_matching_definition_reports_release(self):
        # 只验"作用域匹配才走释放路径"：真实释放（writer 落盘 + 动作登记）由 repro 覆盖，
        # 这里把释放桩掉，断言它确实被调用过一次。
        from wflib import cli as cli_mod

        calls = []
        original = cli_mod._release_writer_locked

        def _stub(ctx, holder):
            calls.append(holder)
            return {"state": "idle"}

        cli_mod._release_writer_locked = _stub
        try:
            payload = self._end({"kind": "preparation", "id": "alpha"})
        finally:
            cli_mod._release_writer_locked = original
        facts = payload.get("facts") or {}
        self.assertTrue(facts.get("released"), facts)
        self.assertEqual(len(calls), 1)
        self.assertIsNone(facts.get("held_scope"))

    def test_retain_without_risk_or_pending_is_refused(self):
        """保留草稿是合法出路，但必须记未验证风险与待处置项（设计稿 §1.3）。"""
        import subprocess

        subprocess.run(["git", "init", "-q"], cwd=str(self.root), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=str(self.root), check=True,
                       capture_output=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=str(self.root), check=True,
                       capture_output=True)
        subprocess.run(["git", "add", "."], cwd=str(self.root), check=True, capture_output=True)
        subprocess.run(["git", "commit", "-qm", "base"], cwd=str(self.root), check=True,
                       capture_output=True)
        (self.root / ".wf" / "user-workflows" / "alpha.md").write_text("# alpha 改过\n", encoding="utf-8")
        disposition = self.root / "disposition.json"
        disposition.write_text(json.dumps({"changes": [
            {"object": ".wf/user-workflows/alpha.md", "action": "retain", "risk": "未验证", "by": "human (test)"}]}),
            encoding="utf-8")
        with self.assertRaises(runs.DefinitionError) as caught:
            runs._end_preparation(_Ctx(self.root), _Args(values={"--disposition": str(disposition)}),
                                  "alpha", ".wf/user-workflows/alpha.md", self.held,
                                  self.held["holder"], True, {"kind": "preparation", "id": "alpha"},
                                  _preparation(self.root))
        self.assertEqual(caught.exception.code, "WF_WORKSPACE_UNRESOLVED")
        self.assertIsNone((_preparation(self.root) or {}).get("ended_at"))

    def test_interrupted_end_self_heals_the_write_right(self):
        """上次写完 ended_at 却中断在释放前：重试必须补做释放，不能永久占着写权。

        （准备会话没有 task/run 绑定，通用 `writer release` 拒绝这种对象——写权只能由本入口放。）
        """
        from wflib import cli as cli_mod

        record = _preparation(self.root)
        record["ended_at"] = records.now_str()
        records.write_json(runs.preparation_path(str(self.root), "alpha"), record)
        calls = []
        original = cli_mod._release_writer_locked
        cli_mod._release_writer_locked = lambda ctx, holder: (calls.append(holder),
                                                             {"state": "idle"})[1]
        try:
            payload = self._end({"kind": "preparation", "id": "alpha"})
        finally:
            cli_mod._release_writer_locked = original
        facts = payload.get("facts") or {}
        self.assertTrue(facts.get("released"), facts)
        self.assertEqual(len(calls), 1, "已结束但写权仍在时没有补做释放")

    def test_uncommitted_edits_block_ending(self):
        import subprocess

        subprocess.run(["git", "init", "-q"], cwd=str(self.root), check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=str(self.root), check=True,
                       capture_output=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=str(self.root), check=True,
                       capture_output=True)
        subprocess.run(["git", "add", "."], cwd=str(self.root), check=True, capture_output=True)
        subprocess.run(["git", "commit", "-qm", "base"], cwd=str(self.root), check=True,
                       capture_output=True)
        (self.root / ".wf" / "user-workflows" / "alpha.md").write_text("# alpha 改过\n", encoding="utf-8")
        with self.assertRaises(runs.DefinitionError) as caught:
            self._end({"kind": "preparation", "id": "alpha"})
        self.assertEqual(caught.exception.code, "WF_WORKSPACE_UNRESOLVED")
        self.assertIsNone((_preparation(self.root) or {}).get("ended_at"))


class RetainedPreparationWipTest(unittest.TestCase):
    """保留记录的**消费侧**：内容变了就不能再算已处置（六轮审查 a-1/b-3）。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wf-prep-retain-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".wf" / "preparations").mkdir(parents=True)
        (self.root / ".wf" / "user-workflows").mkdir(parents=True)
        self.draft = self.root / ".wf" / "user-workflows" / "alpha.md"
        # 真的在 Git 工作区里判"是否仍占着工作区"：保留只对**未提交**的草稿成立
        import subprocess

        self.draft.write_text("# alpha 基线\n", encoding="utf-8")
        for command in (["init", "-q"], ["config", "user.email", "t@example.com"],
                        ["config", "user.name", "t"], ["add", "-A"], ["commit", "-qm", "base"]):
            subprocess.run(["git", *command], cwd=str(self.root), check=True, capture_output=True)
        self.draft.write_text("# alpha 草稿\n", encoding="utf-8")
        digest = "sha256:" + records.sha256_hex(self.draft.read_bytes())
        records.write_json(runs.preparation_path(str(self.root), "alpha"), {
            "schema_version": 1, "id": "alpha", "session_key": "sess-test",
            "scope_paths": [".wf/user-workflows/alpha.md"],
            "authorization": {"source": "decision", "at": records.now_str(),
                              "scope_paths": [".wf/user-workflows/alpha.md"]},
            "validation": {"ok": True, "problems": []},
            "ended_at": records.now_str(),
            "retained_wip": [{"path": ".wf/user-workflows/alpha.md",
                              "preparation_scope": [".wf/user-workflows/alpha.md"],
                              "exists": True, "content_digest": digest,
                              "staged": False, "uncommitted": True,
                              "risk": "未静态校验", "pending": ["补齐 steps"],
                              "recorded_at": records.now_str()}],
        })

    def test_matching_content_is_reported_as_owned(self):
        found = runs.retained_preparation_wip(str(self.root))
        self.assertEqual(len(found), 1, found)
        self.assertEqual([item["path"] for item in found[0]["verified"]],
                         [".wf/user-workflows/alpha.md"])
        self.assertEqual(found[0]["stale"], [])

    def test_changed_content_is_stale(self):
        self.draft.write_text("# alpha 又被改过\n", encoding="utf-8")
        found = runs.retained_preparation_wip(str(self.root))
        self.assertEqual(len(found[0]["stale"]), 1, found)
        self.assertEqual(found[0]["verified"], [])

    def test_uncommitted_deletion_is_stale(self):
        """已入库的草稿被删（删除未提交）仍是"占着工作区"，且内容不复存在 → stale。"""
        self.draft.unlink()
        found = runs.retained_preparation_wip(str(self.root))
        self.assertEqual(len(found), 1, found)
        self.assertFalse(found[0]["stale"][0]["exists"])

    def test_committed_draft_clears_the_retention(self):
        """草稿被提交/移走后保留条件落实，不再挡别的对象取写权。"""
        import subprocess

        subprocess.run(["git", "add", ".wf/user-workflows/alpha.md"], cwd=str(self.root),
                       check=True, capture_output=True)
        subprocess.run(["git", "commit", "-qm", "draft"], cwd=str(self.root), check=True,
                       capture_output=True)
        self.assertEqual(runs.retained_preparation_wip(str(self.root)), [])

    def test_repreparing_closes_the_retention_with_drift_record(self):
        """重新准备＝重新占有草稿：保留关闭，并把"离开期间的改动"记进审计。"""
        self.draft.write_text("# alpha 被外部改过\n", encoding="utf-8")
        previous = records.load_json(runs.preparation_path(str(self.root), "alpha"), {})
        drift = runs._retention_drift(self.root, previous["retained_wip"])
        self.assertEqual([item["path"] for item in drift], [".wf/user-workflows/alpha.md"])


class RecoveringWriterTest(unittest.TestCase):
    """写权在交接中间态（recovering）时不能准备定义（六轮审查 b-4）。"""

    def test_prepare_refuses_recovering(self):
        tmp = tempfile.TemporaryDirectory(prefix="wf-prep-recov-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / ".wf" / "preparations").mkdir(parents=True)
        (root / ".wf" / "user-workflows").mkdir(parents=True)
        (root / ".wf" / "user-workflows" / "alpha.md").write_text("# a\n", encoding="utf-8")
        records.write_json(str(root / ".wf" / "writer.json"),
                           {"state": "recovering", "generation": 4,
                            "holder": {"kind": "session", "id": "other",
                                       "scope": {"object": {"kind": "preparation", "id": "alpha"}}}})
        # 2026-12-04 撤单写者互斥：交接中间态不再阻断准备；现在拦住它的是**人签准备范围**
        # （真实语义决定），而不是写权。
        with self.assertRaises(runs.DefinitionError) as caught:
            runs.prepare(_Ctx(root), _Args(values={"--id": "alpha"}))
        self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")
        self.assertIn("准备范围", json.dumps(caught.exception.facts or {}, ensure_ascii=False))




class EndedPreparationProbeTest(unittest.TestCase):
    """已结束的准备再 --end：只读幂等，不得因探针判死复位别人的写权（复核 10）。"""

    def test_idempotent_end_does_not_reset_foreign_writer(self):
        tmp = tempfile.TemporaryDirectory(prefix="wf-prep-ended-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / ".wf" / "preparations").mkdir(parents=True)
        (root / ".wf" / "user-workflows").mkdir(parents=True)
        (root / ".wf" / "user-workflows" / "alpha.md").write_text("# a\n", encoding="utf-8")
        records.write_json(runs.preparation_path(str(root), "alpha"), {
            "schema_version": 1, "id": "alpha", "session_key": "other",
            "scope_paths": [".wf/user-workflows/alpha.md"],
            "authorization": {"source": "decision", "at": records.now_str(),
                              "scope_paths": [".wf/user-workflows/alpha.md"]},
            "ended_at": records.now_str(),
        })
        records.write_json(str(root / ".wf" / "writer.json"), {
            "state": "held", "generation": 5,
            "holder": {"kind": "session", "id": "other",
                       "scope": {"object": {"kind": "preparation", "id": "alpha"}},
                       "process": {"pid": 999999999, "start": "1"}},
        })
        before = (root / ".wf" / "writer.json").read_bytes()
        result = runs.prepare(_Ctx(root), _Args(flags={"--end"}, values={"--id": "alpha"}))
        self.assertEqual((result or {}).get("code", "WF_OK"), "WF_OK")
        self.assertEqual((root / ".wf" / "writer.json").read_bytes(), before)

    def test_active_end_never_resets_foreign_writer(self):
        """未结束的准备 --end 遇到别人持权：不再 busy 拒绝（2026-12-04 撤单写者互斥），
        但仍不得判死复位别人的写权记录。"""
        tmp = tempfile.TemporaryDirectory(prefix="wf-prep-active-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / ".wf" / "preparations").mkdir(parents=True)
        (root / ".wf" / "user-workflows").mkdir(parents=True)
        (root / ".wf" / "user-workflows" / "alpha.md").write_text("# a\n", encoding="utf-8")
        records.write_json(runs.preparation_path(str(root), "alpha"), {
            "schema_version": 1, "id": "alpha", "session_key": "other",
            "scope_paths": [".wf/user-workflows/alpha.md"],
            "authorization": {"source": "decision", "at": records.now_str(),
                              "scope_paths": [".wf/user-workflows/alpha.md"]},
        })
        records.write_json(str(root / ".wf" / "writer.json"), {
            "state": "held", "generation": 5,
            "holder": {"kind": "session", "id": "other",
                       "scope": {"object": {"kind": "preparation", "id": "alpha"}},
                       "process": {"pid": 999999999, "start": "1"}},
        })
        before = (root / ".wf" / "writer.json").read_bytes()
        runs.prepare(_Ctx(root), _Args(flags={"--end"}, values={"--id": "alpha"}))
        # 允许执行，但绝不改写/复位别人的写权记录
        self.assertEqual((root / ".wf" / "writer.json").read_bytes(), before)


class InstanceBoundTaskGuardTest(unittest.TestCase):
    """实例内任务写入口的三条不变量（七轮审查 b-1 / b-5）：

    ① 实例暂停 ⇒ 其任务写入被冻结（`write_scope` 与 `require_held_for` 两处都要有）；
    ② 受控返工的任务与恢复目标在实例写权作用域下可写（判据是 `sequence_changes` 的登记）；
    ③ 返工任务本身**不写** `run_id`（它仍是独立任务，要独立批准/开工）。
    """

    def _tasks_source(self):
        import pathlib as _p

        from wflib import tasks as tasks_mod

        return _p.Path(tasks_mod.__file__).read_text(encoding="utf-8")

    def test_paused_instance_freezes_task_writes(self):
        count = self._tasks_source().count("instance is paused; its task writes are frozen")
        self.assertGreaterEqual(count, 2, f"两个写入口都要冻结（实际 {count} 处）")

    def test_rework_membership_is_checked_by_registered_fact(self):
        source = self._tasks_source()
        self.assertIn("def _task_in_run(", source)
        self.assertIn("sequence_changes", source)
        self.assertIn("_task_in_run(task, task_id, run_id, run, ctx.root)", source)

    def test_rework_task_stays_independent(self):
        self.assertNotIn('rework["run_id"] = task["run_id"]', self._tasks_source())

    def test_membership_predicate(self):
        """成员资格：步骤任务按 run_id；受控返工 R 可写；恢复目标 T 只在 **R 已归档**后可写。"""
        import tempfile
        from pathlib import Path

        from wflib import tasks as tasks_mod

        tmp = tempfile.TemporaryDirectory(prefix="wf-member-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / ".wf" / "tasks").mkdir(parents=True)

        def _put(task_id, status="in_progress"):
            directory = root / ".wf" / "tasks" / task_id
            directory.mkdir(parents=True, exist_ok=True)
            records.write_json(str(directory / "task.json"),
                               {"id": task_id, "status": status, "title": task_id})

        _put("R1", "in_progress")
        run = {"id": "r1", "sequence_changes": [{"kind": "rework", "task_id": "R1",
                                                 "resume_task": "t1"}]}
        self.assertTrue(tasks_mod._task_in_run({"run_id": "r1"}, "t1", "r1", run, str(root)))
        self.assertTrue(tasks_mod._task_in_run({}, "R1", "r1", run, str(root)))
        self.assertFalse(tasks_mod._task_in_run({}, "t1", "r1", run, str(root)),
                         "R 还没归档时不能改回原任务 T")
        self.assertFalse(tasks_mod._task_in_run({}, "other", "r1", run, str(root)))
        # R 归档后，恢复目标 T 放行
        _put("R1", "archived")
        self.assertTrue(tasks_mod._task_in_run({}, "t1", "r1", run, str(root)))

if __name__ == "__main__":
    unittest.main()
