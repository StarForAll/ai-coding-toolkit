"""C2 的启用登记通道。

C2 阻断的出口写"人调 /wf-start 显式登记当前调用者"，但启用入口既不参与 roots 维护，
也从不写 roots——照出口跑一次仍然被同一判据拦下。设计稿 §1.3 规定"仅人调启用入口可登记"。
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import identity_store, session  # noqa: E402

OTHER = {"kind": "pid", "boot": "b", "pid": 111, "start": "1"}
CURRENT = {"kind": "pid", "boot": "b", "pid": 222, "start": "2"}


class ConcurrentRegistrationTest(unittest.TestCase):
    def _attachment(self):
        return {"roots": [dict(OTHER)], "activation_stale": False}

    def _state(self, root, boot, probe=None):
        return session.ALIVE if root.get("pid") == 111 else session.DEAD

    def test_plain_command_blocks_before_upsert(self):
        attachment = self._attachment()
        with mock.patch.object(session, "state_of_root", side_effect=self._state):
            verdict = identity_store.maintain_roots(attachment, CURRENT)
        self.assertEqual(verdict["action"], "block")
        self.assertEqual(verdict["reason"], identity_store.CONCURRENT_CALLER)
        # 阻断先于 upsert：附件里仍只有旧根
        self.assertEqual(attachment["roots"], [OTHER])

    def test_enable_registers_current_root(self):
        attachment = self._attachment()
        with mock.patch.object(session, "state_of_root", side_effect=self._state):
            verdict = identity_store.maintain_roots(attachment, CURRENT, allow_concurrent=True)
        self.assertEqual(verdict["action"], "disclose")
        self.assertTrue((verdict.get("facts") or {}).get("registered"))
        pids = sorted(root["pid"] for root in attachment["roots"])
        self.assertIn(222, pids)
        self.assertIn(111, pids)

    def test_enable_is_a_roots_command(self):
        from wflib import cli
        self.assertIn("enable", cli.Context.ROOTS_COMMANDS)


class AuthorizeRequiresByTest(unittest.TestCase):
    def test_record_does_not_synthesize_by_from_source(self):
        import inspect
        from wflib import cli
        source = inspect.getsource(cli.cmd_authorize)
        self.assertNotIn('"human:" + str(entry.get("source"))', source)
        self.assertIn('"by": entry.get("by")', source)


if __name__ == "__main__":
    unittest.main()


class FailClosedActivationTest(unittest.TestCase):
    """终轮人裁 #5（2026-12-01）：activation 判定 fail-closed 反转。

    写命令默认需启用；只读豁免显式登记（ACTIVATION_EXEMPT + 子命令级）。
    白名单时代枚举漂移被抓三次（第三/四轮/终轮盲审），反转后新增命令
    默认进入需启用集合——本断言锁住该默认（对未分类命令名取判定）。
    """

    def test_unclassified_command_defaults_to_activation(self):
        from wflib import cli as cli_mod
        self.assertTrue(cli_mod._needs_activation("task-future-command", ["task-future-command"]),
                        "未分类命令必须默认要求启用（fail-closed）")
        self.assertTrue(cli_mod._needs_activation("future-multi", ["future-multi", "write"]),
                        "未分类子命令必须默认要求启用")

    def test_exempt_surface_is_small_and_stable(self):
        from wflib import cli as cli_mod
        exempt = cli_mod.ACTIVATION_EXEMPT
        # 豁免面只含引导层入口、登记通道与只读查询——新增豁免须显式改本断言。
        self.assertEqual(exempt, frozenset({
            "help", "version", "confirm-executor", "enable",
            "status", "ready", "inspect", "lint", "gate", "project",
            "review-status", "spec", "review-context",
        }))

    def test_readonly_subcommands_still_exempt(self):
        from wflib import cli as cli_mod
        for cmd, sub in (("judgments", "show"), ("authorize", "show"), ("sampling", "report"),
                         ("run", "locate"), ("prefs", "show")):
            self.assertFalse(cli_mod._needs_activation(cmd, [cmd, sub]),
                             f"{cmd} {sub} 应为只读豁免")

    def test_write_subcommands_still_require(self):
        from wflib import cli as cli_mod
        for cmd, sub in (("judgments", "add"), ("authorize", "record"), ("sampling", "pick"),
                         ("run", "advance"), ("prefs", "set"), ("verify", "resolve"),
                         ("writer", "acquire"), ("writer-handover", "begin")):
            self.assertTrue(cli_mod._needs_activation(cmd, [cmd, sub]),
                            f"{cmd} {sub} 应要求启用")
