"""对象终态后的写权释放与出口口径（机制稿 §5.3「归档成功后处理写权释放」、§7.4「最后释放」；§1.4 四态③轮换出口）。

防的失败（2026-11-27 主链路实测 + dogfood 会话 2/3/4）：
1. task.abandon / run.finish / run.terminate 持久化成功后写权仍 held——下一个对象被
   `WF_WRITER_BUSY` 挡住，出口"新会话接续"不可执行；
2. 终态收尾的出口仍写"下一对象需在新会话/换身份选择"（身份轮换已退役：
   出口必须直接指 `task-new`/`bind` 这类可执行入口）；
3. status 的 facts.task 缺 directory——help 的 --review-notes 指引说"用 status 回显的
   directory"，回显却没有该字段（承诺位与事实位脱节）。
"""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, runs, session as session_mod, tasks  # noqa: E402

STOP_DECISION = {"subject": "stop t1", "choice": "放弃", "reason": "测试",
                 "at": "2026-11-27T00:00:00Z", "source": "human:test", "object_digest": None}


def _writer_ctx(state="held", scope=None, binding=None):
    """writer 上下文：holder 按传入 scope 构造（task/run 两态共用）。"""
    holder = {"kind": "session", "id": "sess-test", "generation": 3,
              "scope": {"object": scope or {"kind": "task", "id": "t1"}}}
    writer = {"state": state, "generation": 3, "holder": holder}
    ctx = SimpleNamespace(root="/tmp/not-used", writer=lambda: writer,
                          key=lambda: "sess-test", rule_version=lambda: "sha256:" + "0" * 64)
    ctx.require_held = lambda task=None: (None, holder)
    # 实例标识只作事实；单元夹具两侧给同一假 id，
    # 与真实"绑定与请求实例标识一致"同形（缺失该链路的其余事实不经此测试面）。
    ctx.session = lambda required=False: {"instance_id": "inst-test"}
    ctx.platforms = lambda: ["dsh"]
    ctx._binding = binding
    ctx._binding_patch = mock.patch.object(session_mod, "object_ref",
                                           return_value=binding or {})
    return ctx, holder


class TerminalExitTextTest(unittest.TestCase):
    """终态收尾出口统一指向下一对象的真实入口（`task-new`/`bind`，或实例在途时 `run advance`）。"""

    def test_archive_next_terminal_points_to_next_object(self):
        """R12（2026-12-12）：`_archive_next` 只按"实例是否仍在途"给下一步，不再读 write_release。"""
        ctx = SimpleNamespace(root="/tmp/not-used")
        text = tasks._archive_next(ctx, {"terminal": "normal", "run_id": None})
        self.assertIn("task-new", text)
        self.assertNotIn("必须", text)
        self.assertNotIn("write_release", text)

    def test_archive_next_kept_run_still_points_to_advance(self):
        ctx = SimpleNamespace(root="/tmp/not-used")
        task = {"terminal": "normal", "run_id": "run-1"}
        with mock.patch.object(runs, "load_run", return_value={"id": "run-1", "terminal": None}):
            text = tasks._archive_next(ctx, task)
        self.assertIn("run advance", text)

    def test_archive_next_replaced_task_points_at_successor(self):
        """H06：被替换旧任务的下一步是继任者，不是"终止实例"。"""
        ctx = SimpleNamespace(root="/tmp/not-used")
        task = {"terminal": "abnormal", "run_id": "run-1", "successor_id": "s1"}
        with mock.patch.object(runs, "load_run", return_value={"id": "run-1", "terminal": None}):
            text = tasks._archive_next(ctx, task)
        self.assertIn("s1", text)
        self.assertIn("不要用 `run terminate`", text)

    def test_archive_next_direct_abandon_points_at_terminate(self):
        """没有继任者的异常归档：实例层只剩终止这一条真实出口。"""
        ctx = SimpleNamespace(root="/tmp/not-used")
        task = {"terminal": "abnormal", "run_id": "run-1"}
        with mock.patch.object(runs, "load_run", return_value={"id": "run-1", "terminal": None}):
            text = tasks._archive_next(ctx, task)
        self.assertIn("run terminate", text)

    def test_archive_next_terminal_instance_with_open_records_points_at_closing(self):
        """H04：所属实例已结束但记录组未入库时，先续做结案提交再选下一对象。"""
        ctx = SimpleNamespace(root="/tmp/not-used")
        task = {"terminal": "normal", "run_id": "run-1"}
        with mock.patch.object(runs, "load_run",
                               return_value={"id": "run-1", "terminal": "normal",
                                             "closing": {"mode": "normal"}}), \
                mock.patch.object(runs, "_run_record_pending", return_value=(True, "x")):
            text = tasks._archive_next(ctx, task)
        self.assertIn("run finish --run run-1", text)

class TerminateDecisionChannelTest(unittest.TestCase):
    """run terminate 的记录组提交授权通道（2026-11-27 审查 F2）。"""

    def test_terminate_accepts_decision_flag(self):
        from wflib import cli as cli_mod

        self.assertIn("--decision", cli_mod.COMMAND_SUB_FLAGS["run"]["terminate"])

    def test_terminate_decisions_merge_extra(self):
        grant = {"choice": "commit", "subject": [".wf/workflow-runs/r1.json"]}
        self.assertEqual(tasks is not None and
                         __import__("wflib.runs", fromlist=["_terminate_decisions"])
                         ._terminate_decisions({}, [grant]), [grant])


class TaskFactsDirectoryTest(unittest.TestCase):
    """status 的 facts.task 必须带 directory（help 指引的承诺位）。"""

    def test_task_facts_include_directory(self):
        root = Path("/tmp/not-used")
        ctx = SimpleNamespace(root=str(root))
        with mock.patch.object(tasks, "task_dir", return_value=root / ".wf/tasks/t1-slug"), \
             mock.patch("wflib.taskfiles.summary", return_value={"count": 0, "unexpected": []}):
            facts = cli._task_facts(ctx, {"id": "t1", "status": "in_progress", "phase": "plan"})
        self.assertEqual(facts["directory"], ".wf/tasks/t1-slug")


if __name__ == "__main__":
    unittest.main()
