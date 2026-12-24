"""`write_scope` 的实例/环境门禁（2026-12-06 收敛）。

绑定是指针，不是写入许可；实例标识只作事实。仍保留的门禁是平台可用、任务存在、
实例归属/结案/暂停/终态/游标——这些是执行顺序事实，不是会话所有权。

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

from wflib import cli, records, runs, session, tasks  # noqa: E402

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
            "schema_version": 2,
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
        # R12（2026-12-12）：绑定文件不再被读取——这里仍写出旧形状，
        # 正是为了证明"有它也不影响判定"。
        records.write_json(str(self.root) + f"/.wf/session-bindings/{KEY}.json",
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
    def test_gate1_no_binding_allowed(self):
        self._task()
        self.assertEqual(self._scope(), ("task", None))

    def test_gate1_task_bound_ok(self):
        self._task()
        self._bind(kind="task", obj_id=TASK_ID)
        self.assertEqual(self._scope(), ("task", None))

    # -- 门禁 2：实例归属 ---------------------------------------------------
    def test_gate2_task_not_in_run_reports_history(self):
        self._task(run_id="some-other-run")          # 记录不存在
        self._run()
        self._bind(kind="run", obj_id=RUN_ID)
        self._rejected("WF_HISTORY_UNRESOLVED")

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
        self._rejected("WF_ACTION_INCOMPLETE")

    # -- 门禁 4：暂停冻结 ---------------------------------------------------
    def test_gate4_paused_freezes(self):
        self._task(run_id=RUN_ID)
        self._run(paused=True, paused_reason="休息")
        self._bind(kind="run", obj_id=RUN_ID)
        self._rejected("WF_ACTION_INCOMPLETE")

    def test_abnormal_closing_allows_paused_instance_postcondition(self):
        """已确认的异常终止计划可以收尾；暂停只约束继续开发。"""
        self._task(run_id=RUN_ID)
        self._run(paused=True, closing={"mode": "abnormal"})
        task = tasks._recheck_instance_state(
            _Ctx(self.root), TASK_ID, allow_closing=True)
        self.assertEqual(task.get("id"), TASK_ID)

    def test_normal_closing_still_respects_pause(self):
        self._task(run_id=RUN_ID)
        self._run(paused=True, closing={"mode": "normal"})
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._recheck_instance_state(
                _Ctx(self.root), TASK_ID, allow_closing=True)
        self.assertEqual(caught.exception.code, "WF_ACTION_INCOMPLETE")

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

    # -- 实例标识：只作事实，不再阻断 ---------------------------------------
    def test_gate7_instance_id_differs_allowed(self):
        self._task()
        self._bind(kind="task", obj_id=TASK_ID, instance_id="inst-other")
        self.assertEqual(self._scope(), ("task", None))

    def test_gate7_binding_lost_instance_id_allowed(self):
        self._task()
        self._bind(kind="task", obj_id=TASK_ID, instance_id="")
        self.assertEqual(self._scope(), ("task", None))

    def test_gate7_request_lost_instance_id_allowed(self):
        self._task()
        self._bind(kind="task", obj_id=TASK_ID)
        self.assertEqual(self._scope(_Ctx(self.root, instance_id=None)), ("task", None))

    # -- 绑定到别的任务：指针可自由切换 -------------------------------------
    def test_bound_to_other_task_allowed(self):
        self._task()
        self._bind(kind="task", obj_id="2026-dddddddddddddddddddddddddddddddd")
        self.assertEqual(self._scope(), ("task", None))


if __name__ == "__main__":
    unittest.main()
