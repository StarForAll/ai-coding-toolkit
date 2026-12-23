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
    def test_retired_threshold_key_is_unknown_warning(self):
        with tempfile.TemporaryDirectory() as root:
            config = Path(root) / ".wf" / "project-config.json"
            config.parent.mkdir(parents=True)
            config.write_text(json.dumps({"debug_repeat_threshold": "not-a-number"}),
                              encoding="utf-8")
            loaded, problems = cli.config.load_project_config(root, allow_missing=True)
            self.assertIsInstance(loaded, dict)
            self.assertTrue(any(item.get("key") == "debug_repeat_threshold"
                                and item.get("level") == "warning"
                                for item in problems))

    def test_debug_repeat_helpers_are_retired(self):
        self.assertFalse(hasattr(gates, "debug_pending"))
        self.assertFalse(hasattr(gates, "debug_pending_tolerant"))
        self.assertFalse(hasattr(gates, "merged_failures"))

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
