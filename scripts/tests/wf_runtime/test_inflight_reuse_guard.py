"""宿主身份歧义时写命令不再自动选对象（2026-12-07）。

`inflight_reuse` = 宿主会话标识与在途会话不一致（hook 单槽复用）：这一轮写入的默认指针
可能属于另一个聊天。机制能识别到歧义时不替人/模型选对象——写命令要求显式 `--task`；
只读命令不受影响（它们不改对象，默认解析继续可用）。

区分力：删掉 dispatch 的守卫，`test_write_requires_explicit_task` 即红。
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli  # noqa: E402


class InflightReuseGuardTest(unittest.TestCase):
    def _dispatch(self, argv, state="inflight_reuse"):
        handler = mock.Mock(return_value={"code": "WF_OK", "facts": {}})
        ctx = mock.Mock()
        ctx._resolution = {"state": state,
                           "evidence": {"host_session_id": "new", "session_key": "k"}}
        ctx.command = None
        ctx.args = None
        with mock.patch.object(cli, "COMMANDS", {argv[0]: handler}), \
                mock.patch.object(cli, "_default_task_id", return_value="T1"), \
                mock.patch.object(cli, "validate_usage"), \
                mock.patch.object(cli, "reject_draft_conflicts"), \
                mock.patch.object(cli, "remember_envelope"):
            try:
                cli.dispatch(ctx, argv)
            except cli.CliError as exc:
                return exc, handler
        return None, handler

    def test_write_requires_explicit_task(self):
        error, handler = self._dispatch(["task-pause"])
        self.assertIsInstance(error, cli.CliError)
        self.assertEqual(error.code, "WF_USAGE_INVALID")
        self.assertIn("inflight_reuse", error.facts.get("reason", ""))
        self.assertIn("--task", error.facts["exits"][0])
        handler.assert_not_called()

    def test_explicit_task_is_still_accepted(self):
        error, handler = self._dispatch(["task-pause", "--task", "T1", "--reason", "x"])
        self.assertIsNone(error)
        handler.assert_called_once()

    def test_read_command_keeps_the_default(self):
        error, handler = self._dispatch(["judgments", "show"])
        self.assertIsNone(error)
        handler.assert_called_once()

    def test_unambiguous_identity_keeps_the_default(self):
        error, handler = self._dispatch(["task-pause"], state="host_resume")
        self.assertIsNone(error)
        handler.assert_called_once()


class RunAndStopGuardTest(unittest.TestCase):
    """没有 --task 出口的写入口按同一规则守卫：run 写要 --run，stop 要无歧义会话。"""

    def _ctx(self):
        ctx = mock.Mock()
        ctx.root = "/nonexistent"
        ctx._resolution = {"state": "inflight_reuse", "evidence": {"host_session_id": "n"}}
        ctx.key = lambda required=True: "k"
        return ctx

    def _args(self, **values):
        args = mock.Mock()
        args.value = lambda name: values.get(name)
        args.flag = lambda name: bool(values.get(name))
        return args

    def test_run_write_requires_explicit_run(self):
        from wflib import runs

        with mock.patch("wflib.session.load_binding",
                        return_value={"object": {"kind": "run", "id": "R1"}}):
            with self.assertRaises(cli.CliError) as caught:
                runs._run_id_or_binding(self._ctx(), self._args())
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")
        self.assertIn("explicit --run", caught.exception.facts["reason"])

    def test_run_read_keeps_binding(self):
        from wflib import runs

        with mock.patch("wflib.session.load_binding",
                        return_value={"object": {"kind": "run", "id": "R1"}}):
            self.assertEqual(runs._run_id_or_binding(self._ctx(), self._args(), write=False), "R1")

    def test_explicit_run_wins(self):
        from wflib import runs

        self.assertEqual(runs._run_id_or_binding(self._ctx(), self._args(**{"--run": "R2"})), "R2")

    def test_stop_with_explicit_task_passes_the_guard(self):
        """知道要收哪个任务时，`--task` 就能消除歧义（不必换终端）。"""
        args = self._args(**{"--task": "T1", "--draft": True})
        with mock.patch("wflib.session.load_binding", return_value=None), \
                mock.patch("wflib.tasks.load_task", return_value=None):
            with self.assertRaises(cli.CliError) as caught:
                cli.cmd_stop(self._ctx(), args)
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
        self.assertEqual(caught.exception.facts.get("missing_task"), "T1")

    def test_stop_requires_an_unambiguous_session(self):
        with self.assertRaises(cli.CliError) as caught:
            cli.cmd_stop(self._ctx(), self._args())
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")
        self.assertIn("stop requires", caught.exception.facts["reason"])


if __name__ == "__main__":
    unittest.main()