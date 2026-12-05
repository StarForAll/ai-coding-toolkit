"""`write_scope` 的实例/绑定门禁（2026-12-05，写权降级批 1）。

背景：`write_scope` 是实例归属与冻结的**唯一**门禁。`writer.json` 状态机删除后，
`require_held_for` 的 run 分支不再存在——本文件把那七项门禁固定成有断言的事实，
防止删除时静默丢掉真门禁。

七项（顺序同实现）：
1 绑定存在        2 实例归属        3 结案冻结        4 暂停冻结
5 终态            6 游标聚焦        7 实例标识匹配

每条都是**正例 + 反例**：正例证明合法路径仍放行，反例证明该门禁真的在拦。
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, runs, session, tasks  # noqa: E402

KEY = "sess-A"
INSTANCE = "inst-1"
TASK_ID = "2026-aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
RUN_ID = "run-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"


class _Ctx:
    """`write_scope` 只用到 root / key / session / platforms 四项。"""

    def __init__(self, root, *, instance_id=INSTANCE):
        self.root = str(root)
        self._instance_id = instance_id

    def key(self, required=True):
        return KEY

    def session(self, required=True):
        return {"provider": "wf", "source": "auto", "instance_id": self._instance_id}

    def platforms(self):
        # provider=wf + source=auto 时 check_platforms 直接放行（无需安装记录）
        return []


def _git(root, *args):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    subprocess.run(["git", *args], cwd=str(root), check=True, capture_output=True, env=env)


class WriteScopeGatesTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _git(self.root, "init", "-q")
        _git(self.root, "commit", "-q", "--allow-empty", "-m", "init")
        (self.root / ".wf" / "tasks").mkdir(parents=True, exist_ok=True)
        (self.root / ".wf" / "workflow-runs").mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self._tmp.cleanup()

    # -- 构造 ---------------------------------------------------------------
    def _task(self, *, task_id=TASK_ID, run_id=None, status="in_progress"):
        task = tasks.new_task_record("ordinary", "门禁用例")
        task.update({"id": task_id, "status": status, "run_id": run_id})
        directory = self.root / ".wf" / "tasks" / tasks.dir_name(task_id, task["title"])
        directory.mkdir(parents=True, exist_ok=True)
        tasks.save_task(str(self.root), str(directory), task)
        return task

    def _run(self, *, cursor_task=TASK_ID, **overrides):
        run = {
            "id": RUN_ID,
            "status": "in_progress",
            "paused": False,
            "terminal": None,
            "closing": None,
            "cursor": {"task_id": cursor_task} if cursor_task else {},
            "sequence_changes": [],
            "step_results": {},
            "task_map": {},
        }
        run.update(overrides)
        runs.save_run(str(self.root), run)
        return run

    def _bind(self, *, kind, obj_id, instance_id=INSTANCE):
        session.save_binding(str(self.root), KEY,
                             {"object": {"kind": kind, "id": obj_id},
                              "instance_id": instance_id})

    # -- 断言辅助 -----------------------------------------------------------
    def _scope(self, ctx=None):
        return tasks.write_scope(ctx or _Ctx(self.root), TASK_ID)

    def _rejected(self, expected_code, ctx=None):
        """返回 (code, facts)；未抛错即失败。"""
        try:
            self._scope(ctx)
        except (tasks.TaskError, cli.CliError) as exc:
            self.assertEqual(exc.code, expected_code, f"expected {expected_code}, got {exc.code}: {exc.facts}")
            return exc.code, exc.facts
        self.fail(f"write_scope 未拒绝（expected {expected_code}）")

    # -- 门禁 1：绑定存在 ---------------------------------------------------
    def test_gate1_no_binding_rejected(self):
        self._task()
        self._rejected("WF_BINDING_MISMATCH")

    def test_gate1_task_bound_ok(self):
        self._task()
        self._bind(kind="task", obj_id=TASK_ID)
        self.assertEqual(self._scope(), ("task", None))

    # -- 门禁 2：实例归属 ---------------------------------------------------
    def test_gate2_task_not_in_run_rejected(self):
        self._task(run_id="some-other-run")          # 不属于该实例
        self._run()
        self._bind(kind="run", obj_id=RUN_ID)
        self._rejected("WF_BINDING_MISMATCH")

    def test_gate2_task_in_run_ok(self):
        self._task(run_id=RUN_ID)
        self._run()
        self._bind(kind="run", obj_id=RUN_ID)
        self.assertEqual(self._scope(), ("run", RUN_ID))

    # -- 门禁 3：结案冻结 ---------------------------------------------------
    def test_gate3_closing_freezes(self):
        self._task(run_id=RUN_ID)
        self._run(closing={"mode": "abnormal"})
        self._bind(kind="run", obj_id=RUN_ID)
        self._rejected("WF_SEMANTIC_DECISION")

    # -- 门禁 4：暂停冻结 ---------------------------------------------------
    def test_gate4_paused_freezes(self):
        self._task(run_id=RUN_ID)
        self._run(paused=True, paused_reason="休息")
        self._bind(kind="run", obj_id=RUN_ID)
        self._rejected("WF_SEMANTIC_DECISION")

    # -- 门禁 5：终态 -------------------------------------------------------
    def test_gate5_terminal_rejected(self):
        self._task(run_id=RUN_ID)
        self._run(terminal="normal")
        self._bind(kind="run", obj_id=RUN_ID)
        self._rejected("WF_BINDING_MISMATCH")

    # -- 门禁 6：游标聚焦 ---------------------------------------------------
    def test_gate6_cursor_elsewhere_rejected(self):
        self._task(run_id=RUN_ID)
        self._run(cursor_task="2026-cccccccccccccccccccccccccccccccc")
        self._bind(kind="run", obj_id=RUN_ID)
        self._rejected("WF_BINDING_MISMATCH")

    # -- 门禁 7：实例标识匹配 -----------------------------------------------
    def test_gate7_instance_id_differs_rejected(self):
        self._task()
        self._bind(kind="task", obj_id=TASK_ID, instance_id="inst-other")
        self._rejected("WF_BINDING_MISMATCH")

    def test_gate7_binding_lost_instance_id_rejected(self):
        self._task()
        self._bind(kind="task", obj_id=TASK_ID, instance_id="")
        self._rejected("WF_RECORD_INVALID")

    def test_gate7_request_lost_instance_id_rejected(self):
        self._task()
        self._bind(kind="task", obj_id=TASK_ID)
        self._rejected("WF_IDENTITY_UNRESOLVED", ctx=_Ctx(self.root, instance_id=None))

    # -- 绑定到别的任务 -----------------------------------------------------
    def test_bound_to_other_task_rejected(self):
        self._task()
        self._bind(kind="task", obj_id="2026-dddddddddddddddddddddddddddddddd")
        self._rejected("WF_BINDING_MISMATCH")


if __name__ == "__main__":
    unittest.main()
