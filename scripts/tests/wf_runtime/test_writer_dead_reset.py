"""写权诊断出口语义（判死复位机制已于 2026-12-05 删除，记录只作诊断）。

场景：会话持写权后直接关终端（未 release）。旧实现 acquire 一律 WF_WRITER_BUSY，
恢复必须人跑两遍 repair + 指纹；锁内存活探测（lock.verify_holder）明明已能机械判定
「登记持锁者进程已死」。现在 acquire 在同一把锁内消费该事实：判死→复位回 idle
（代次+1、maintenance_results 追加 origin=auto-probe 回执）后正常授予；
判活/不可判/维护持有/recovering → 维持原 busy 出口（人工 repair）。


"""

import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import lock, writer  # noqa: E402


class StatParsingSingleSourceTest(unittest.TestCase):
    """`/proc/<pid>/stat` 解析只有一处（2026-12-01 r1 审查 R1-01）。

    授予端（`session.Probe.stat_of`）与探测端（`lock.proc_state`）必须读同一个字段：
    comm 可含空格与括号（`prctl(PR_SET_NAME)` 允许），整行按空白切分会把第 22 字段错位，
    活持有者被判成 PID 复用。
    """

    def test_comm_with_spaces_and_parens_keeps_starttime(self):
        # state 之后 20 个字段：ppid pgrp session tty_nr tpgid flags ... starttime 在第 20 个
        line = "123 (editor helper) S 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19\n"
        record = lock.stat_fields(line)
        self.assertEqual(record["comm"], "editor helper")
        self.assertEqual(record["state"], "S")
        self.assertEqual(record["start"], "19")
        closed = "123 (a)b) R 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 20\n"
        self.assertEqual(lock.stat_fields(closed)["comm"], "a)b")
        self.assertEqual(lock.stat_fields(closed)["start"], "20")

    def test_proc_state_and_probe_agree_on_live_pid(self):
        from wflib import session as session_mod

        pid = os.getpid()
        self.assertEqual(lock.proc_state(pid)[1], session_mod.Probe().stat_of(pid)["start"])

    def test_short_stat_line_is_unknown(self):
        self.assertEqual(lock.proc_state(os.getpid())[0], "running")
        with self.assertRaises(ValueError):
            lock.stat_fields("123 (x) S 1 2\n")


class StandaloneProcStartTest(unittest.TestCase):
    """独立入口（repair/uninstall）自含的 starttime 解析与运行时同口径（r2 审查覆盖声明）。

    两个入口不导入 wflib（独立性约束），各自持有一份解析；comm 含空格时整行切分会把
    starttime 错位、把活进程误报成 PID 复用。用真进程对照两处读数。
    """

    def test_standalone_parsers_agree_on_spaced_comm(self):
        import runpy
        import subprocess
        import sys

        child = subprocess.Popen([
            sys.executable, "-c",
            "import ctypes, time; ctypes.CDLL(None).prctl(15, b'editor helper', 0, 0, 0); time.sleep(30)",
        ])
        try:
            expected = lock.proc_start(child.pid)
            self.assertIsNotNone(expected)
            for name in ("repair.py", "uninstall.py"):
                module = runpy.run_path(str(REPO / "docs/workflows/wf/payload/bin" / name))
                self.assertEqual(module["_proc_start"](child.pid), expected, name)
        finally:
            child.kill()
            child.wait()


if __name__ == "__main__":
    unittest.main()
