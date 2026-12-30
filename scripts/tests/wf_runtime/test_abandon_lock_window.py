"""放弃的 git 提交必须在**锁外**（机制稿 §4.1）。

历史状态：`task-abandon` / `task-replace` / `run terminate` 共用 `_apply_abandon()`，
两处提交（WIP 去向、放弃记录组）都在调用方的 `with lock.acquire(...)` 内执行——8s
pre-commit hook 下并发写命令 5s 后 `WF_WRITER_BUSY`（`analysis/revisions-mechanism.md` 的 P2，
archive 同场景不受影响）。archive/stop 早已按同一机制在锁外提交。

现在的形状：`lock.outside()` 释放调用方的锁、跑 git 子进程、再把锁装回**同一句柄**
（调用方的 `with` 退出仍释放当前锁）；`_apply_abandon` / `_abandon_resume` 的提交都走它，
回锁后重读记录（`_reload_after_git`），不拿锁外的旧内存继续写。

本文件钉两侧：① 结构上 tasks.py 里没有 `_commit_paths` 落在锁窗口内，放弃的两处提交
只经 `lock.outside`；② 行为上提交期间另一执行单元能取到项目锁，回锁后句柄仍持锁。
"""

import ast
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
TASKS_REL = "docs/workflows/wf/payload/lib/wflib/tasks.py"
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import lock, records, tasks  # noqa: E402

ABANDON_FUNCS = ("_apply_abandon", "_abandon_resume")


def _source_tree():
    return ast.parse((REPO / TASKS_REL).read_text(encoding="utf-8"))


def _parents(tree):
    parent = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent[child] = node
    return parent


def _lock_windows(tree):
    """tasks.py 里每个 `with lock.acquire(...)` 的行区间（含其体内语句）。"""
    windows = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.With):
            continue
        for item in node.items:
            call = item.context_expr
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                    and call.func.attr == "acquire"
                    and getattr(call.func.value, "id", None) == "lock"):
                windows.append((node.lineno, node.end_lineno))
    return windows


def _function(tree, name):
    node = next(item for item in tree.body
                if isinstance(item, ast.FunctionDef) and item.name == name)
    return node


def _calls(node, name):
    return [item for item in ast.walk(node)
            if isinstance(item, ast.Call) and isinstance(item.func, ast.Name)
            and item.func.id == name]


class AbandonCommitBoundaryStructureTest(unittest.TestCase):
    def test_no_commit_call_lives_inside_the_lock(self):
        """结构断言：tasks.py 的 git 提交不能出现在 `with lock.acquire(...)` 体内。"""
        tree = _source_tree()
        windows = _lock_windows(tree)
        self.assertTrue(windows, "tasks.py 仍应有项目锁窗口（判定与记录写）")
        commits = _calls(tree, "_commit_paths")
        self.assertTrue(commits, "git 提交必须有唯一实现")
        for call in commits:
            inside = [window for window in windows if window[0] <= call.lineno <= window[1]]
            self.assertFalse(inside, f"_commit_paths 在 {call.lineno} 行落在锁窗口 {inside} 内")

    def test_abandon_commits_only_go_through_lock_outside(self):
        """放弃的两处提交只经 `lock.outside`（释放调用方的锁再回锁）。"""
        tree = _source_tree()
        parents = _parents(tree)
        for name in ABANDON_FUNCS:
            function = _function(tree, name)
            commits = _calls(function, "_commit_paths")
            self.assertTrue(commits, f"{name} 应当有 git 提交")
            for call in commits:
                holder = parents.get(call)
                self.assertIsInstance(
                    holder, ast.Lambda,
                    f"{name}:{call.lineno} 的 _commit_paths 必须包在 lock.outside 的 lambda 里")
                outer = parents.get(holder)
                self.assertIsInstance(outer, ast.Call, f"{name}:{call.lineno} 缺少 lock.outside 调用")
                self.assertEqual(getattr(outer.func, "attr", None), "outside",
                                 f"{name}:{call.lineno} 的提交必须经 lock.outside")

    def test_business_commit_is_followed_by_a_record_reload(self):
        """锁外交出期间别的写者可以改记录：回锁后必须重读，再继续写。"""
        tree = _source_tree()
        function = _function(tree, "_apply_abandon")
        reloads = [call.lineno for call in _calls(function, "_reload_after_git")]
        self.assertTrue(reloads, "`_apply_abandon` 提交后必须重读任务记录")
        outsides = [node.lineno for node in ast.walk(function)
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "outside"]
        self.assertEqual(len(outsides), 2, "放弃本体应有两处锁外提交")
        self.assertLess(min(outsides), min(reloads), "重读必须发生在首处锁外提交之后")
        self.assertGreater(min(reloads), min(outsides))
        self.assertLess(min(reloads), max(outsides), "重读必须先于记录组提交")


class LockOutsidePrimitiveTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="wf-lock-outside-")

    def _take_in_thread(self, timeout=1.0):
        outcome = {}

        def take():
            try:
                with lock.acquire(self.root, holder_hint="other-session", timeout=timeout):
                    outcome["ok"] = True
            except Exception as exc:  # noqa: BLE001
                outcome["error"] = repr(exc)

        thread = threading.Thread(target=take)
        thread.start()
        thread.join(timeout=5)
        return outcome

    def test_callback_runs_without_the_lock_and_handle_stays_owned(self):
        handle = lock.acquire(self.root, holder_hint="task-abandon")
        acquired = {}

        def callback():
            acquired.update(self._take_in_thread())
            return "done"

        result = lock.outside(handle, self.root, callback, holder_hint="task-abandon")
        self.assertEqual(result, "done")
        self.assertTrue(acquired.get("ok"), f"提交期间取锁失败（仍是持锁提交）：{acquired}")
        self.assertFalse(handle._released, "回锁后同一句柄必须仍持锁")
        self.assertIsNotNone(handle.fd)
        # 回锁后确实挡得住别的执行单元（不是只把字段写回去）
        blocked = self._take_in_thread(timeout=0.2)
        self.assertNotIn("ok", blocked, "回锁后不应还能取到锁")
        handle.release()
        self.assertTrue(self._take_in_thread().get("ok"), "释放后应当可取锁")

    def test_released_handle_is_rejected(self):
        handle = lock.acquire(self.root)
        handle.release()
        with self.assertRaises(lock.LockError):
            lock.outside(handle, self.root, lambda: None)

    def test_callback_error_still_reacquires_the_lock(self):
        handle = lock.acquire(self.root)

        def boom():
            raise RuntimeError("commit failed")

        with self.assertRaises(RuntimeError):
            lock.outside(handle, self.root, boom)
        self.assertFalse(handle._released, "回调失败也必须回锁（调用方还要按记录收尾）")
        handle.release()


class ReloadAfterCommitTest(unittest.TestCase):
    """回锁后必须按磁盘事实继续：记录不在原位/已归档/revision 变了都停下给出口。"""

    def setUp(self):
        self.task_id = "2026-" + "c" * 32
        self.root = tempfile.mkdtemp(prefix="wf-abandon-reload-")
        self.path = os.path.join(self.root, ".wf", "tasks", f"{self.task_id}-t")
        os.makedirs(self.path)
        self.ctx = type("C", (), {"root": self.root})()
        self.record = {"schema_version": 2, "id": self.task_id, "revision": 4,
                       "status": "in_progress", "phase": "execute", "title": "t"}
        records.write_json(os.path.join(self.path, "task.json"), self.record)

    def test_unchanged_record_is_returned(self):
        fresh = tasks._reload_after_git(self.ctx, self.task_id, self.path, 4)
        self.assertEqual(fresh.get("revision"), 4)

    def test_revision_change_stops_with_a_reentry_exit(self):
        changed = dict(self.record, revision=5)
        records.write_json(os.path.join(self.path, "task.json"), changed)
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._reload_after_git(self.ctx, self.task_id, self.path, 4)
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertIn("task-abandon", str(caught.exception.next))

    def test_record_moved_to_archive_is_a_binding_mismatch(self):
        os.remove(os.path.join(self.path, "task.json"))
        archived = os.path.join(self.root, ".wf", "tasks", "archive", "2026-12",
                                f"{self.task_id}-t")
        os.makedirs(archived)
        records.write_json(os.path.join(archived, "task.json"),
                           dict(self.record, status="archived", terminal="abnormal"))
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._reload_after_git(self.ctx, self.task_id, self.path, 4)
        self.assertEqual(caught.exception.code, "WF_BINDING_MISMATCH")

    def test_missing_record_is_target_missing(self):
        os.remove(os.path.join(self.path, "task.json"))
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._reload_after_git(self.ctx, self.task_id, self.path, 4)
        self.assertEqual(caught.exception.code, "WF_TARGET_MISSING")


class AbandonResumeLockWindowTest(unittest.TestCase):
    def test_resume_commits_while_the_lock_is_free(self):
        """`_abandon_resume` 是持锁进入的：记录组提交期间必须放掉调用方的锁。"""
        task_id = "2026-" + "a" * 32
        with tempfile.TemporaryDirectory(prefix="wf-abandon-resume-") as root:
            directory = os.path.join(root, ".wf", "tasks", "archive", "2026-12",
                                     f"{task_id}-keep")
            os.makedirs(directory)
            record = {"schema_version": 2, "id": task_id, "revision": 3,
                      "status": "archived", "terminal": "abnormal", "phase": "finish",
                      "title": "keep", "archived_at": "2026-12-01T00:00:00.000000Z"}
            records.write_json(os.path.join(directory, "task.json"), record)
            tasks.bind_record_identity(root, directory)
            handle = lock.acquire(root, holder_hint="task-abandon")
            acquired = {}

            def probe(root_arg, paths, message, moved_from=None, force_paths=None,
                      expected_ids=None, task=None):
                def take():
                    try:
                        with lock.acquire(root, holder_hint="other-session", timeout=1.0):
                            acquired["ok"] = True
                    except Exception as exc:  # noqa: BLE001
                        acquired["error"] = repr(exc)

                thread = threading.Thread(target=take)
                thread.start()
                thread.join(timeout=5)
                return {"committed": True, "paths": list(paths)}

            ctx = type("C", (), {"root": root})()
            # 续做的"是否已结案"判据现在是 `settlement_facts`（记录组事实），不再用
            # `_record_committed` 探路；提交后的回读仍是 `_record_committed`。
            with mock.patch.object(tasks, "_commit_paths", side_effect=probe), \
                    mock.patch.object(tasks, "_record_committed", return_value=True), \
                    mock.patch.object(tasks, "_moved_from", return_value=None):
                payload, returned = tasks._abandon_resume(ctx, task_id, handle)
            self.assertEqual((payload or {}).get("code"), "WF_OK")
            self.assertIs(returned, handle, "锁句柄身份必须稳定（调用方的 with 退出要释放它）")
            self.assertTrue(acquired.get("ok"), f"记录组提交期间取锁失败：{acquired}")
            self.assertFalse(handle._released)
            handle.release()


if __name__ == "__main__":
    unittest.main()
