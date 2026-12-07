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

    def test_debug_inputs_only_read_the_threshold_for_rulings(self):
        """普通 Check 不带裁定时不读阈值；录入 debug-ruling 时才严格取值。"""
        from wflib import tasks

        def _raise():
            raise cli.CliError("WF_CAPABILITY_UNAVAILABLE",
                               {"key": "debug_repeat_threshold", "reason": "bad value"})

        task = {"execution": {"debug_declarations": [], "human_decisions": []}}
        tasks._apply_debug_inputs(task, [{"subject": "plan-q-1：是", "choice": "是"}], threshold=_raise)
        with self.assertRaises(cli.CliError):
            tasks._apply_debug_inputs(
                {"execution": {"debug_declarations": [], "human_decisions": [],
                               "actions": []}},
                [{"subject": "debug-ruling-v1-1", "choice": "同一问题"}], threshold=_raise)

    def test_trigger_derivation_does_not_need_the_threshold(self):
        """复盘触发只看是否裁过「同一问题」：不再把阈值当输入（门禁不因配置失败）。"""
        task = {"execution": {"human_decisions": [
            {"subject": "debug-ruling-v1-1", "choice": "同一问题"}]}}
        triggers = gates.debug_repeat_triggers(task)
        self.assertEqual([item["ref"] for item in triggers], ["debug-ruling-v1-1"])


if __name__ == "__main__":
    unittest.main()
