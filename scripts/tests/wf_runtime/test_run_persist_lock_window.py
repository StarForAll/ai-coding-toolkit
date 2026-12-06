"""实例收尾的记录组提交必须在**锁外**（机制稿 §4.1）。

历史状态：`run terminate` 的主路径与两个入口的 `persist_pending` 重入都在
`with lock.acquire(...)` 内跑 `_persist_run_records`——它是 git 子进程（可能含
hook/签名），持锁时长等于提交时长，别的会话拿到的是"锁被占"而不是"提交在跑"。
`run finish` 的主路径此前已改为锁外，同一批没有覆盖其余三条路径（4dde409b）。

现在的形状（三条路径同一实现）：
锁内 = 业务判定 + 终态写（`persist_pending`）→ **锁外** = `_commit_run_records`
（写完成态记录、提交记录组、从 Git 读回核对、必要时回滚）。

本文件钉两侧：① 结构上没有任何 `_persist_run_records` / `_commit_run_records` 调用落在
`with lock.acquire(...)` 体内；② 行为上重入在提交期间确实放掉了项目锁（另一执行单元能取到）。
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
RUNS_REL = "docs/workflows/wf/payload/lib/wflib/runs.py"
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import lock, records, runs  # noqa: E402

RUN_ID = "run-lock-window"
COMMIT_FUNCS = ("_persist_run_records", "_commit_run_records")


def _source_tree():
    return ast.parse((REPO / RUNS_REL).read_text(encoding="utf-8"))


def _project_lock_windows(tree):
    """runs.py 里每个 `with lock.acquire(...)` 的行区间（含其体内语句）。"""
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


def _calls_to(tree, names):
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id in names:
            found.append((node.lineno, node.func.id))
    return found


class RunPersistLockWindowTest(unittest.TestCase):
    def test_no_record_commit_call_lives_inside_the_lock(self):
        """结构断言：记录组的写盘/提交只能出现在锁窗口之外。"""
        tree = _source_tree()
        windows = _project_lock_windows(tree)
        self.assertTrue(windows, "runs.py 应当仍有项目锁窗口（判定与记录写）")
        calls = _calls_to(tree, COMMIT_FUNCS)
        self.assertTrue(calls, "记录组提交必须有唯一实现")
        for line, name in calls:
            inside = [window for window in windows if window[0] <= line <= window[1]]
            self.assertFalse(inside, f"{name} 在 {line} 行落在锁窗口 {inside} 内："
                                     "记录组提交是 git 子进程，机制稿 §4.1 要求在锁外执行")

    def test_reentry_releases_the_callers_lock_before_committing(self):
        """`_pending_persist` 是持锁进入的：提交前必须释放调用方的锁。"""
        tree = _source_tree()
        function = next(node for node in tree.body
                        if isinstance(node, ast.FunctionDef) and node.name == "_pending_persist")
        releases = [node.lineno for node in ast.walk(function)
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "release"]
        commits = [line for line, _name in _calls_to(function, ("_commit_run_records",))]
        self.assertTrue(releases, "`_pending_persist` 必须释放调用方的项目锁")
        self.assertTrue(commits, "`_pending_persist` 的提交走唯一实现")
        self.assertLess(max(releases), min(commits), "释放必须发生在提交之前")

    def test_persist_implementation_never_takes_the_lock_itself(self):
        """提交层不自己取锁：锁边界只由入口决定，避免同一函数两种锁状态。"""
        tree = _source_tree()
        for name in ("_persist_run_records", "_commit_run_records"):
            function = next(node for node in tree.body
                            if isinstance(node, ast.FunctionDef) and node.name == name)
            acquires = [node.lineno for node in ast.walk(function)
                        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "acquire"]
            self.assertFalse(acquires, f"{name} 不应自己取项目锁")

    def test_reentry_can_commit_while_another_writer_takes_the_lock(self):
        """行为断言：重入提交期间另一个执行单元能取到项目锁（即锁真的交出去了）。"""
        with tempfile.TemporaryDirectory(prefix="wf-run-lockwin-") as root:
            os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
            handle = lock.acquire(root, holder_hint="run finish")
            acquired = {}

            def probe(*_args, **_kwargs):
                def take_lock():
                    try:
                        with lock.acquire(root, holder_hint="other-session", timeout=1.0):
                            acquired["ok"] = True
                    except Exception as exc:  # noqa: BLE001
                        acquired["error"] = repr(exc)

                thread = threading.Thread(target=take_lock)
                thread.start()
                thread.join(timeout=5)
                return {"persisted": True, "commit": {"committed": True},
                        "record": f".wf/workflow-runs/{RUN_ID}.json",
                        "records": [], "committed": [], "missing_records": [],
                        "uncovered": []}

            ctx = type("C", (), {"root": root})()
            run = {"id": RUN_ID, "terminal": "normal", "ended_at": records.now_str(),
                   "action": {"id": "run.finish", "state": "persist_pending"},
                   "closing": {"mode": "normal", "at": records.now_str(), "record_group": []},
                   "definition": {}, "inputs": {}, "step_results": {}}
            with mock.patch.object(runs, "_persist_run_records", side_effect=probe):
                result = runs._pending_persist(ctx, run, RUN_ID, [], "finish", handle)
            self.assertTrue(acquired.get("ok"),
                            f"提交期间取锁失败（仍是持锁提交）：{acquired}")
            self.assertEqual(result.get("code"), "WF_OK")
            self.assertTrue((result.get("facts") or {}).get("resumed"))
            self.assertTrue(handle._released, "重入必须释放调用方的项目锁")


if __name__ == "__main__":
    unittest.main()