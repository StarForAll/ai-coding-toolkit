"""审查四入口的会话绑定门禁（2026-12-05，写权降级批 1 / §2.8）。

背景：`review` 的 launch / import / decide / accept-unknown 经 `_require_held_for_task` 转发。
此前该转发只调 `require_held_for`，而后者在写权空闲/他人持有时回退到"缺 scope 不作作用域
核对"——等于**不核会话绑定**。结果：会话 A 可以给会话 B 绑定的任务写 verdict。
本文件把"四入口共用同一门禁"固定成断言。
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, records, review, runs, session, tasks  # noqa: E402

KEY = "sess-A"
INSTANCE = "inst-1"
TASK_ID = "2026-eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"
OTHER_TASK = "2026-ffffffffffffffffffffffffffffffff"


class _Ctx:
    def __init__(self, root, *, key=KEY, instance_id=INSTANCE):
        self.root = str(root)
        self._key = key
        self._instance_id = instance_id

    def key(self, required=True):
        return self._key

    def session(self, required=True):
        return {"provider": "wf", "source": "auto", "instance_id": self._instance_id}

    def platforms(self):
        return []

    def require_held(self, *, task=None, run=None):
        # 写权只作诊断：与 `cli.Context.require_held` 同形的合成视图（本任务批 1 后
        # 该函数的 run 分支被删除，门禁全部由 `write_scope` 承担）。
        return {}, {"kind": "session", "id": self._key, "generation": 0,
                    "scope": {"object": None, "preparation": None}, "synthetic": True}


class ReviewWriteScopeTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        subprocess.run(["git", "init", "-q"], cwd=str(self.root), check=True, capture_output=True, env=env)
        subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "init"],
                       cwd=str(self.root), check=True, capture_output=True, env=env)
        (self.root / ".wf" / "tasks").mkdir(parents=True)
        self.task = self._make_task(TASK_ID)

    def tearDown(self):
        self._tmp.cleanup()

    def _make_task(self, task_id):
        task = tasks.new_task_record("ordinary", "审查门禁用例")
        task.update({"id": task_id, "status": "in_progress", "phase": "check"})
        directory = self.root / ".wf" / "tasks" / tasks.dir_name(task_id, task["title"])
        directory.mkdir(parents=True, exist_ok=True)
        tasks.save_task(str(self.root), str(directory), task)
        return task

    def _bind(self, kind, obj_id):
        # R12（2026-12-12）：绑定文件不再被读取——这里仍写出旧形状，
        # 正是为了证明"有它也不影响判定"。
        records.write_json(str(self.root) + f"/.wf/session-bindings/{KEY}.json",
                           {"object": {"kind": kind, "id": obj_id}, "instance_id": INSTANCE})

    def _code(self, ctx=None):
        try:
            tasks.write_scope(ctx or _Ctx(self.root), TASK_ID)
        except (tasks.TaskError, cli.CliError) as exc:
            return exc.code
        return None

    def test_unbound_session_allowed(self):
        self.assertIsNone(self._code())

    def test_bound_to_other_task_allowed(self):
        self._make_task(OTHER_TASK)
        self._bind("task", OTHER_TASK)
        self.assertIsNone(self._code())

    def test_bound_to_same_task_allowed(self):
        self._bind("task", TASK_ID)
        self.assertIsNone(self._code())

    def test_instance_id_mismatch_allowed(self):
        self._bind("task", TASK_ID)
        self.assertIsNone(self._code(_Ctx(self.root, instance_id="inst-other")))

    def test_review_commands_are_wired_to_the_gate(self):
        """门禁在**命令入口**：launch/import/decide 走 `_review_command`，
        accept-unknown 有独立 handler；两处都必须调 `write_scope`。

        `review-context` 只写项目树外暂存材料，不写项目记录，故不核绑定。
        """
        source = (REPO / "docs" / "workflows" / "wf" / "payload" / "lib" / "wflib" / "cli.py").read_text(
            encoding="utf-8")
        self.assertIn('if kind in ("launch", "import", "decide"):', source,
                      "`_review_command` 必须对写轮次/判定的三个子命令核绑定")
        self.assertEqual(source.count("tasks_mod.write_scope(ctx, task_id)"), 2,
                         "review 门禁接线点数量变化：新增写记录入口必须同样核绑定")


if __name__ == "__main__":
    unittest.main()
