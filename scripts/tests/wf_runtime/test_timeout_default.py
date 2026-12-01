"""验证命令默认必须有上界（终审 P3-3）。

0 仍合法，但只能是显式 opt-in；发行缺省改为 1800 秒，避免一条挂起的开工验证
把项目锁一起卡死。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import config  # noqa: E402


class TimeoutDefaultTest(unittest.TestCase):
    def test_default_is_1800(self):
        self.assertEqual(config.DEFAULTS["verification_timeout_seconds"], 1800)
        self.assertEqual(config.skeleton()["verification_timeout_seconds"], 1800)

    def test_zero_is_explicit_opt_in(self):
        value, problem = config.value_of({"verification_timeout_seconds": 0}, [],
                                         "verification_timeout_seconds")
        self.assertIsNone(problem)
        self.assertEqual(value, 0)

    def test_missing_key_falls_back_to_1800(self):
        value, problem = config.value_of(None, [], "verification_timeout_seconds")
        self.assertIsNone(problem)
        self.assertEqual(value, 1800)


if __name__ == "__main__":
    unittest.main()


class TimeoutClassificationTest(unittest.TestCase):
    """超时是"已运行被杀"的失败事实（2026-12-01 第七轮盲审 P2）。

    旧实现把 TimeoutExpired 与 spawn 失败都归 not_run——超时被误报"未跑"，
    且反复超时永远不进 debug_repeat 的 failed 计数。现在超时 → failed。
    """

    def test_timeout_is_failed_not_not_run(self):
        import sys as _sys
        _sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))
        from wflib import check as check_mod
        import subprocess as _sp

        verification = {"id": "v-t", "invocation": {"kind": "argv",
                        "argv": ["python3", "-c", "import time; time.sleep(30)"],
                        "required": True}, "cwd": "."}
        ctx = type("C", (), {"root": str(REPO)})()
        task = type("T", (), {})()

        original_run = check_mod.subprocess.run

        def fake_run(argv, **kw):
            raise _sp.TimeoutExpired(cmd=" ".join(map(str, argv)), timeout=kw.get("timeout"))

        check_mod.subprocess.run = fake_run
        try:
            entry = check_mod._run_argv(ctx, task, verification, log_dir=str(REPO / "tmp"))
        finally:
            check_mod.subprocess.run = original_run
        self.assertEqual(entry.get("status"), "failed",
                         f"超时必须是 failed（现状={entry.get('status')}）")
        self.assertIn("timed out", str(entry.get("summary")))
