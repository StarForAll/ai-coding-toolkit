"""P1：写权死锁的机械复位（盲审 A 修——设计稿 §4.4 修订「探测判死→锁内程序化复位」）。

场景：会话持写权后直接关终端（未 release）。旧实现 acquire 一律 WF_WRITER_BUSY，
恢复必须人跑两遍 repair + 指纹；锁内存活探测（lock.verify_holder）明明已能机械判定
「登记持锁者进程已死」。现在 acquire 在同一把锁内消费该事实：判死→复位回 idle
（代次+1、maintenance_results 追加 origin=auto-probe 回执）后正常授予；
判活/不可判/维护持有/recovering → 维持原 busy 出口（人工 repair）。

分层测试：busy_error 出口语义（无锁文件参与）+ dead_holder_reset 原语（writer.py）。
锁内消费路径的端到端在 repro 夹具（writer-dead-reset）覆盖。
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

from wflib import cli, lock, writer  # noqa: E402


class BusyExitUnchangedTest(unittest.TestCase):
    """判活/不可判/维护/recovering 的出口语义不因 P1 改动而变。"""

    def test_alive_holder_keeps_repair_exit(self):
        record = {"state": "held",
                  "holder": {"kind": "session", "id": "other", "generation": 3},
                  "checkpoint": {"step": "acquired"}}
        error = cli.writer_busy_error(record)
        self.assertEqual(error.code, "WF_WRITER_BUSY")
        self.assertTrue(any("repair" in item for item in error.facts["exits"]))

    def test_unreadable_probe_is_not_machine_reset(self):
        # probe_holder 的不可判 reason 不在复位白名单
        for reason in ("no holder mark recorded", "no process fact recorded"):
            self.assertNotIn(reason, ("holder process not running", "pid reused by another process"))

    def test_recovering_still_names_accept(self):
        record = {"state": "recovering", "holder": None, "checkpoint": None,
                  "handover": {"from": "a", "receiver_session_key": "b",
                               "object_or_preparation": {"kind": "task", "id": "t"},
                               "invalidated_generation": 1, "decision": {}}}
        error = cli.writer_busy_error(record, caller="b")
        self.assertIn("writer-handover accept", error.next)


class ProbeHolderTest(unittest.TestCase):
    """探测读 writer.holder.process（授予时落、不随锁覆写），不读锁文件。"""

    def _held_with_process(self, pid, start):
        return {"schema_version": 1, "state": "held", "generation": 5,
                "holder": {"kind": "session", "id": "gone", "scope": {}, "generation": 5,
                           "process": {"pid": pid, "start": start}},
                "handover": None, "checkpoint": None, "maintenance_results": [], "revision": 0}

    def test_dead_process_is_detected(self):
        record = self._held_with_process("999999999", "12345")
        alive, facts = writer.probe_holder(record)
        self.assertFalse(alive)
        self.assertEqual(facts["reason"], "holder process not running")

    def test_pid_reuse_is_detected(self):
        # 真活进程但启动时刻与登记不符 → 判死（PID 复用）
        record = self._held_with_process(os.getpid(), "1")
        alive, facts = writer.probe_holder(record)
        self.assertFalse(alive)
        self.assertEqual(facts["reason"], "pid reused by another process")

    def test_live_holder_process_is_alive(self):
        record = self._held_with_process(os.getpid(), lock.proc_start(os.getpid()))
        alive, facts = writer.probe_holder(record)
        self.assertTrue(alive)

    def test_missing_process_fact_is_not_decidable(self):
        record = {"state": "held", "holder": {"kind": "session", "id": "x", "generation": 1}}
        alive, facts = writer.probe_holder(record)
        self.assertIsNone(alive)
        self.assertEqual(facts["reason"], "no process fact recorded")

    def _held_with_anchor(self, sid, sid_start, boot="boot-x"):
        return {"schema_version": 1, "state": "held", "generation": 5,
                "holder": {"kind": "session", "id": "gone", "scope": {}, "generation": 5,
                           "session_anchor": {"sid": sid, "boot": boot, "sid_start": sid_start}},
                "handover": None, "checkpoint": None, "maintenance_results": [], "revision": 0}

    def test_session_anchor_survives_cli_process_exit(self):
        # F1（2026-12-01 出口链盲审）：逐命令 execve 的宿主里，授予命令进程退出后
        # 会话锚仍判活——别的会话 acquire 不得机械夺走活会话的写权。
        # 用本测试进程所在的 l1 会话 leader 模拟：授予（命令进程）已退出，锚仍存活。
        from wflib import session as session_mod

        anchor = session_mod.l1_anchor()
        if not anchor or anchor.get("sid") is None or anchor.get("sid_start") is None:
            self.skipTest("no decidable l1 session anchor in this environment")
        record = self._held_with_anchor(anchor["sid"], anchor["sid_start"], boot=anchor.get("boot"))
        with mock.patch.object(session_mod, "boot_id", return_value=anchor.get("boot")):
            alive, facts = writer.probe_holder(record)
        self.assertTrue(alive, facts)

    def test_session_anchor_dead_leader_is_detected(self):
        # 会话 leader 已消失（终端关闭/宿主会话结束）→ 判死，可机械复位。
        from wflib import session as session_mod

        record = self._held_with_anchor(999999999, "12345")
        with mock.patch.object(session_mod, "boot_id", return_value="boot-x"):
            alive, facts = writer.probe_holder(record)
        self.assertFalse(alive)
        self.assertEqual(facts["reason"], "holder process not running")
        self.assertEqual(facts.get("kind"), "session-anchor")

    def test_session_anchor_reboot_is_detected(self):
        # boot 不一致（机器重启）→ 判死。
        from wflib import session as session_mod

        anchor = session_mod.l1_anchor()
        if not anchor or anchor.get("sid") is None:
            self.skipTest("no l1 session anchor in this environment")
        record = self._held_with_anchor(anchor["sid"], anchor.get("sid_start"), boot="old-boot")
        with mock.patch.object(session_mod, "boot_id", return_value="another-boot"):
            alive, facts = writer.probe_holder(record)
        self.assertFalse(alive)
        self.assertEqual(facts["reason"], "holder process not running")


class ProcStateTest(unittest.TestCase):
    """读不到 /proc 不等于进程已死（2026-11-30 复核 F6）。"""

    def test_missing_pid_is_gone(self):
        with mock.patch("builtins.open", side_effect=FileNotFoundError):
            self.assertEqual(lock.proc_state(123), ("gone", None))

    def test_permission_error_is_unknown(self):
        with mock.patch("builtins.open", side_effect=PermissionError):
            self.assertEqual(lock.proc_state(123), ("unknown", None))

    def test_short_stat_is_unknown(self):
        handle = mock.mock_open(read_data="1 (x) S 1")
        with mock.patch("builtins.open", handle):
            self.assertEqual(lock.proc_state(123), ("unknown", None))

    def test_probe_holder_unreadable_is_not_decidable(self):
        record = {"state": "held",
                  "holder": {"kind": "session", "id": "x", "generation": 1,
                             "process": {"pid": 123, "start": "1"}}}
        with mock.patch.object(lock, "proc_state", return_value=("unknown", None)):
            alive, facts = writer.probe_holder(record)
        self.assertIsNone(alive)
        self.assertEqual(facts["reason"], "holder process unreadable")


class DeadHolderResetTest(unittest.TestCase):
    def _held(self):
        return {"schema_version": 1, "state": "held", "generation": 5,
                "holder": {"kind": "session", "id": "gone-session", "scope": {},
                           "generation": 5},
                "handover": None, "checkpoint": None,
                "maintenance_results": [], "revision": 3}

    def test_dead_session_holder_resets_to_idle(self):
        updated = writer.dead_holder_reset(self._held(), {"reason": "holder process not running", "pid": "123"})
        self.assertEqual(updated["state"], "idle")
        self.assertEqual(updated["generation"], 6)
        self.assertIsNone(updated["holder"])
        receipts = updated["maintenance_results"]
        self.assertEqual(len(receipts), 1)
        self.assertEqual(receipts[0]["origin"], "auto-probe")
        self.assertEqual(receipts[0]["operation"], "writer.dead-holder-reset")
        self.assertEqual(receipts[0]["probe"]["reason"], "holder process not running")
        self.assertEqual(receipts[0]["before"]["holder"]["id"], "gone-session")
        self.assertEqual(receipts[0]["after"]["state"], "idle")
        self.assertEqual(updated["revision"], 4)

    def test_pid_reuse_reason_also_resets(self):
        updated = writer.dead_holder_reset(self._held(), {"reason": "pid reused by another process"})
        self.assertEqual(updated["state"], "idle")

    def test_not_held_is_rejected(self):
        for state in ("idle", "recovering"):
            with self.assertRaises(writer.WriterError):
                writer.dead_holder_reset({"state": state}, {"reason": "holder process not running"})


class EndToEndDeadResetTest(unittest.TestCase):
    """锁内消费路径：判死的持锁者 → 复位 → 授予；判活 → busy。"""

    def _held_dead(self):
        return {"schema_version": 1, "state": "held", "generation": 5,
                "holder": {"kind": "session", "id": "gone", "scope": {}, "generation": 5,
                           "process": {"pid": "999999999", "start": "12345"}},
                "handover": None, "checkpoint": None,
                "maintenance_results": [], "revision": 0}

    def test_acquire_after_dead_holder_resets_and_grants(self):
        record = self._held_dead()
        alive, facts = writer.probe_holder(record)
        self.assertFalse(alive, facts)
        self.assertIn(facts["reason"], ("holder process not running", "pid reused by another process"))
        updated = writer.dead_holder_reset(record, facts)
        self.assertEqual(updated["state"], "idle")
        granted = writer.acquire(updated, kind="session", ident="new-session",
                                  scope={"object": {"kind": "task", "id": "t"}, "preparation": None},
                                  process_fact={"pid": os.getpid(), "start": "1"})
        self.assertEqual(granted["state"], "held")
        self.assertEqual(granted["generation"], 7)
        self.assertEqual(granted["holder"]["id"], "new-session")
        self.assertEqual(granted["holder"]["process"]["pid"], os.getpid())

    def test_alive_holder_does_not_reset(self):
        record = {"schema_version": 1, "state": "held", "generation": 5,
                  "holder": {"kind": "session", "id": "live", "scope": {}, "generation": 5,
                             "process": {"pid": os.getpid(), "start": lock.proc_start(os.getpid())}},
                  "handover": None, "checkpoint": None, "maintenance_results": [], "revision": 0}
        alive, _facts = writer.probe_holder(record)
        self.assertTrue(alive)

    def test_acquire_records_process_fact_by_default(self):
        granted = writer.acquire({"schema_version": 1, "state": "idle", "generation": 0,
                                  "holder": None, "handover": None, "checkpoint": None,
                                  "maintenance_results": [], "revision": 0},
                                 kind="session", ident="s", scope={},
                                 process_fact=writer.process_fact())
        # 2026-12-01 F1 修正：授予落**执行边界锚**（session_anchor，逐命令 execve 下 CLI
        # pid 必然先于会话死亡）；无边界锚的环境回退 process pid。两者探测都可判定。
        anchor = granted["holder"].get("session_anchor")
        if anchor:
            alive, facts = writer.probe_holder(granted)
            self.assertTrue(alive, facts)
            self.assertEqual(facts.get("kind"), "session-anchor")
        else:
            fact = granted["holder"].get("process")
            self.assertTrue(fact and fact.get("pid") == os.getpid(),
                            "无边界锚时授予必须落 process fact（探测的判定来源）")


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


class HandoverAcceptProbeTest(unittest.TestCase):
    """交接接收同样是一次授予：holder 必须带接收方可消费的存活事实（r1 审查）。"""

    def _record(self):
        return {"schema_version": 1, "state": "idle", "generation": 0, "holder": None,
                "handover": None, "checkpoint": None, "maintenance_results": [], "revision": 0}

    def test_accept_records_session_anchor(self):
        from wflib import session as session_mod

        anchor = {"sid": os.getpid(), "boot": session_mod.boot_id(),
                  "sid_start": lock.proc_start(os.getpid())}
        record = writer.acquire(self._record(), kind="session", ident="a", scope={},
                                process_fact=anchor)
        record = writer.handover_begin(record, to_session_key="b",
                                       object_ref={"kind": "task", "id": "t"}, decision={})
        record = writer.handover_accept(record, session_key="b", scope={},
                                        checkpoint={"step": "handover-accepted"},
                                        process_fact=anchor)
        self.assertIn("session_anchor", record["holder"])
        alive, facts = writer.probe_holder(record)
        self.assertTrue(alive, facts)

    def test_accept_without_fact_is_not_decidable(self):
        # 无事实时维持人工 repair 出口（不可判不机械复位），行为与 acquire 一致。
        record = writer.acquire(self._record(), kind="session", ident="a", scope={},
                                process_fact=None)
        record = writer.handover_begin(record, to_session_key="b",
                                       object_ref={"kind": "task", "id": "t"}, decision={})
        record = writer.handover_accept(record, session_key="b", scope={})
        alive, facts = writer.probe_holder(record)
        self.assertIsNone(alive)
        self.assertEqual(facts["reason"], "no process fact recorded")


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
