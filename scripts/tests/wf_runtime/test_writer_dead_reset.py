"""`/proc/<pid>/stat` 解析与独立入口对拍（2026-12-01 r1/R1-01；2026-12-10 收敛）。

写权判死复位已在 2026-12-05 退役；锁仍把持锁者事实（pid/start）写进锁文件供
`WF_WRITER_BUSY` 诊断，所以 starttime 解析必须与 repair/uninstall 的自含实现同口径：
comm 可含空格与括号，整行按空白切分会错位并把活持有者判成 PID 复用。
本文件只锁这两件事：运行时解析只有一处、两个独立入口的读数与真进程一致。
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

    授予端（`lock.stat_record`）与探测端（`lock.proc_state`）必须读同一个字段：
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

    def test_proc_state_and_stat_record_agree_on_live_pid(self):
        pid = os.getpid()
        self.assertEqual(lock.proc_state(pid)[1], lock.stat_record(pid)["start"])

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
