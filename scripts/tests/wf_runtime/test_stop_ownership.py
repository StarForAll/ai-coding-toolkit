"""stop 的归属门禁与空 subject 守卫（§21；2026-11-28 外审 A2-2）。

区分力：
- 空 subject + 只有自身控制记录（b 桶）时不再被"工作区有未提交差异"误拒；
- 空 subject + 本任务业务 WIP（e 桶）仍拒绝；
- keep/commit 接受本任务 a∪e（a 是 baseline-apply 等回执路径），仍拒绝他人路径。
"""

import contextlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, tasks  # noqa: E402

TASK = "2026-" + "a" * 32
CONTROL = f".wf/tasks/{TASK}/task.json"


class StopOwnershipTest(unittest.TestCase):
    def _task(self):
        return {"schema_version": 2, "id": TASK, "status": "in_progress", "phase": "execute",
                "handoff": {}, "execution": {"actions": []}, "plan": {}}

    def _go(self, choice, subject, e_paths=None, *, a_paths=None, b_paths=None,
            uncommitted=None, touch=None, leftover_after_commit=None, task_id=None,
            events=None, handoff=None, replace_previous=False):
        root = tempfile.mkdtemp()
        (Path(root) / ".wf").mkdir(exist_ok=True)
        ctx = mock.Mock(root=root)
        ctx.key = lambda required=True: "s-k"
        # 2026-12-05：`stop_work` 现走 `write_scope`（实例/绑定门禁的唯一实现），
        # 夹具须提供真实 binding 形状（含 instance_id）与可核的会话事实。
        ctx.session = lambda required=True: {"provider": "wf", "source": "auto",
                                             "instance_id": "inst-1"}
        ctx.platforms = lambda: []
        decision = {"source": "human:x", "at": "t", "subject": subject,
                    "object_digest": "", "choice": choice, "reason": "r"}
        if replace_previous:
            decision["replace_previous"] = True
        decisions = [decision]
        if choice == "commit":
            # 夹具路径在空工作树中，Git 内容身份为缺失。保留真实授权核对及锁外提交断言。
            digest = tasks._delivery_grant_digest(
                "session.stop", task_id or TASK, tasks.delivery_blob_ids(root, tasks.subject_paths(subject)))
            decision["object_digest"] = digest
            decisions.append({"source": "human:x", "at": "t", "subject": subject,
                              "object_digest": digest, "choice": "commit", "reason": "grant"})
        classified = {"buckets": {"a": list(a_paths or []), "b": list(b_paths or []),
                                  "c": [], "d": [], "e": list(e_paths or []), "f": []},
                      "candidates": list(e_paths or []) + list(a_paths or []),
                      "touch_paths": list(touch or ["pkg/**"])}
        task = self._task()
        if handoff is not None:
            task["handoff"] = handoff

        def start(ctx_, directory, current, kind, holder, inputs, steps):
            current["action"] = {"id": "a1", "state": "doing"}
            return current, {"id": "a1"}

        def finish(ctx_, directory, current, kind, holder, inputs, action, **kwargs):
            current["action"] = {"id": "a1", "state": "done"}
            return current

        dirty_calls = [list(uncommitted if uncommitted is not None else (e_paths or [])),
                       list(leftover_after_commit if leftover_after_commit is not None else [])]

        def dirty(_root):
            return dirty_calls.pop(0) if dirty_calls else []

        class FakeLock:
            def __init__(self, hint):
                self.hint = hint

            def release(self):
                if events is not None:
                    events.append("release:" + self.hint)

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def acquire(root_, holder_hint="x", scopes=None):
            if events is not None:
                events.append("acquire:" + holder_hint)
            return FakeLock(holder_hint)

        with mock.patch.object(tasks.session_mod, "object_ref",
                               return_value={"kind": "task", "id": TASK}), \
                mock.patch("wflib.lock.acquire", side_effect=acquire), \
                mock.patch.object(tasks, "action_holder",
                                  return_value=({"holder": {}}, {"holder": {}})), \
                mock.patch.object(tasks, "task_dir", return_value=root), \
                mock.patch.object(tasks.records, "load_json", return_value=task), \
                mock.patch.object(tasks, "approved_touch_paths", return_value=list(touch or ["pkg/**"])), \
                mock.patch.object(tasks, "task_receipts", return_value=[]), \
                mock.patch.object(tasks.scope, "classify_candidates", return_value=classified), \
                mock.patch.object(tasks.scope, "uncommitted_paths", side_effect=dirty), \
                mock.patch.object(tasks.scope, "git", return_value=(0, "", "")), \
                mock.patch.object(tasks, "_commit_paths",
                                  side_effect=lambda *a, **k: (events.append("commit")
                                                               if events is not None else None)
                                  or {"committed": True}), \
                mock.patch.object(tasks, "_start_task_action", side_effect=start), \
                mock.patch.object(tasks, "_finish_task_action", side_effect=finish), \
                mock.patch.object(tasks.fingerprint, "item",
                                  side_effect=lambda root_, path: {"path": path, "digest": "sha256:x",
                                                                  "exists": True, "kind": "file"}):
            try:
                tasks.stop_work(ctx, decisions, choice, task_id=task_id)
            except tasks.TaskError as exc:
                return exc.code, exc.facts
        return None, None

    def test_second_stop_requires_explicit_replace_previous(self):
        wip = {"decision": {"choice": "keep", "at": "t"}, "paths": ["pkg/a.py"],
               "resolved": None}
        code, facts = self._go("keep", "pkg/a.py", e_paths=["pkg/a.py"],
                               handoff={"wip": wip})
        self.assertEqual(code, "WF_SEMANTIC_DECISION")
        self.assertEqual(facts["previous"]["paths"], ["pkg/a.py"])

    def test_second_stop_with_replace_previous_proceeds(self):
        wip = {"decision": {"choice": "keep", "at": "t"}, "paths": ["pkg/a.py"],
               "resolved": None}
        code, _facts = self._go("keep", "pkg/a.py", e_paths=["pkg/a.py"],
                                handoff={"wip": wip}, replace_previous=True)
        self.assertIsNone(code)

    def test_explicit_task_records_the_wip_object(self):
        """`stop --task` 正式收工：WIP 记录要带上对象（此前 object_ref 未绑定会内部错误）。"""
        recorded = {}

        def start_action(ctx_, path_, task_, kind, holder, inputs, steps):
            fresh = dict(task_, action={"id": "a1"})
            recorded.clear()
            recorded.update(fresh)
            return fresh, {"id": "a1"}

        def finish_action(ctx_, path_, task_, kind, holder, inputs, action, **kwargs):
            fresh = dict(task_, action={"id": "a1", "state": "done"})
            recorded.clear()
            recorded.update(fresh)
            return fresh

        class FakeLock:
            def release(self):
                pass

        with mock.patch.object(tasks.session_mod, "object_ref", return_value=None), \
                mock.patch("wflib.lock.acquire", return_value=FakeLock()), \
                mock.patch.object(tasks, "action_holder",
                                  return_value=({"holder": {}}, {"holder": {}})), \
                mock.patch.object(tasks, "task_dir", return_value=tempfile.mkdtemp()), \
                mock.patch.object(tasks.records, "load_json", return_value=self._task()), \
                mock.patch.object(tasks.records, "write_json",
                                  side_effect=lambda path, payload: recorded.update(payload)), \
                mock.patch.object(tasks, "approved_touch_paths", return_value=["pkg/**"]), \
                mock.patch.object(tasks, "task_receipts", return_value=[]), \
                mock.patch.object(tasks.scope, "classify_candidates",
                                  return_value={"buckets": {key: [] for key in "abcdef"},
                                                "candidates": [], "attributed": [],
                                                "touch_paths": ["pkg/**"]}), \
                mock.patch.object(tasks.scope, "uncommitted_paths", return_value=[]), \
                mock.patch.object(tasks, "_start_task_action", side_effect=start_action), \
                mock.patch.object(tasks, "_finish_task_action", side_effect=finish_action):
            decision = {"source": "human:x", "at": "t", "subject": [], "object_digest": "",
                        "choice": "keep", "reason": "r"}
            tasks.stop_work(mock.Mock(root="/tmp/wf-stop-x", key=lambda required=True: "k"),
                            [decision], "keep", task_id=TASK)
        self.assertEqual(recorded["handoff"]["wip"]["object"],
                         {"kind": "task", "id": TASK})

    def test_commit_runs_outside_the_project_lock(self):
        """git 提交（含 hook/签名）不持项目锁：提交发生在 release 之后、回锁之前。"""
        events = []
        code, facts = self._go("commit", ["pkg/a.py"], e_paths=["pkg/a.py"], events=events)
        self.assertIsNone(code, facts)
        self.assertIn("commit", events)
        self.assertLess(events.index("acquire:stop"), events.index("release:stop"))
        self.assertLess(events.index("release:stop"), events.index("commit"))
        self.assertIn("acquire:stop-record", events)

    def test_keep_rejects_foreign_path(self):
        code, facts = self._go("keep", "pkg/own.py,pkg/theirs.py", ["pkg/own.py"])
        self.assertEqual(code, "WF_WORKSPACE_UNRESOLVED")
        self.assertIn("pkg/theirs.py", facts.get("foreign") or [])

    def test_commit_rejects_foreign_path(self):
        code, facts = self._go("commit", "pkg/own.py,pkg/theirs.py", ["pkg/own.py"])
        self.assertEqual(code, "WF_WORKSPACE_UNRESOLVED")
        self.assertIn("pkg/theirs.py", facts.get("foreign") or [])

    def test_empty_subject_with_only_control_records_is_allowed(self):
        code, facts = self._go("keep", "", [], b_paths=[CONTROL], uncommitted=[CONTROL])
        self.assertIsNone(code)

    def test_empty_subject_with_business_wip_is_rejected(self):
        code, facts = self._go("keep", "", ["pkg/a.py"], uncommitted=["pkg/a.py"])
        self.assertEqual(code, "WF_RECORD_INVALID")
        self.assertIn("pkg/a.py", facts["unlisted"])

    def test_keep_accepts_receipt_bucket_path(self):
        code, facts = self._go("keep", ".wf/baseline.md", [], a_paths=[".wf/baseline.md"],
                               uncommitted=[".wf/baseline.md"],
                               touch=["pkg/**", ".wf/baseline.md"])
        self.assertIsNone(code)

    def test_commit_accepts_receipt_bucket_path(self):
        code, facts = self._go("commit", ".wf/baseline.md", [], a_paths=[".wf/baseline.md"],
                               uncommitted=[".wf/baseline.md"],
                               touch=["pkg/**", ".wf/baseline.md"],
                               leftover_after_commit=[])
        self.assertIsNone(code)


if __name__ == "__main__":
    unittest.main()
