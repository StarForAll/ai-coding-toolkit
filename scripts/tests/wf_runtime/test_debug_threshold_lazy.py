"""非法 debug_repeat_threshold 必须阻断依赖它的判断（不能静默放宽门禁）。"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, gates  # noqa: E402


class DebugThresholdLazyTest(unittest.TestCase):
    def test_invalid_value_blocks_with_capability_error(self):
        with tempfile.TemporaryDirectory() as root:
            config = Path(root) / ".wf" / "project-config.json"
            config.parent.mkdir(parents=True)
            config.write_text(json.dumps({"debug_repeat_threshold": "not-a-number"}),
                              encoding="utf-8")
            ctx = cli.Context(Path(root), [])
            with self.assertRaises(cli.CliError) as caught:
                ctx.debug_threshold()
            self.assertEqual(getattr(caught.exception, "code", None), "WF_CAPABILITY_UNAVAILABLE")
            self.assertIn("debug_repeat_threshold",
                          json.dumps(getattr(caught.exception, "facts", {}) or {},
                                     ensure_ascii=False))

    def test_default_threshold_still_works(self):
        self.assertEqual(gates.debug_pending({}, None)["pending"], [])

    def test_tolerant_reader_degrades_to_a_fact(self):
        """诊断提醒的消费点不再让坏配置挡住业务判断：降级为 unavailable 事实。"""
        def _raise():
            raise cli.CliError("WF_CAPABILITY_UNAVAILABLE",
                               {"key": "debug_repeat_threshold", "reason": "bad value"})

        state = gates.debug_pending_tolerant({}, _raise)
        self.assertEqual(state["pending"], [])
        self.assertIsNone(state["threshold"])
        self.assertIn("debug_repeat_threshold", state["unavailable"])

    def test_debug_ruling_is_ignored(self):
        """debug-ruling 已退役：不再消费、不再读阈值。"""
        from wflib import tasks

        def _raise():
            raise cli.CliError("WF_CAPABILITY_UNAVAILABLE",
                               {"key": "debug_repeat_threshold", "reason": "bad value"})

        task = {"execution": {"debug_declarations": [], "human_decisions": []}}
        tasks._apply_debug_inputs(task, [{"subject": "debug-ruling-v1-1",
                                          "choice": "同一问题"}])
        self.assertEqual(task["execution"]["human_decisions"], [])

    def test_task_check_does_not_read_debug_threshold(self):
        """提醒键不得阻断 Check：task-check 主路径不调用严格 getter。"""
        import inspect
        from wflib import tasks

        source = inspect.getsource(tasks.cmd_task_check)
        self.assertNotIn("ctx.debug_threshold", source)

    def test_trigger_derivation_does_not_include_debug(self):
        """复盘触发只有返工：`debug-ruling` 的历史答复不产生触发项。

        R9（2026-12-11）：旧的 `gates.debug_repeat_triggers` 桩函数（恒返回空集合、
        产品零调用）已删除；这里直接核触发集合的派生判据，而不是再养一个空壳。
        """
        import tempfile

        task = {"id": "t1", "execution": {"human_decisions": [
            {"subject": "debug-ruling-v1-1", "choice": "同一问题"}]}}
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(gates.retrospective_triggers(root, task), [])


if __name__ == "__main__":
    unittest.main()
