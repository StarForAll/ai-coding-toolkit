"""开工验证的人工项不再恒判过期（2026-12-05，批 3 / C1）。

防的失败：规划同时含 `consume_at=start` 的 manual 项与 argv 项时，manual 项的结果没有
`definition_digest`，而锁内复核对**全部**返回项比对摘要 → 恒判过期 → 整组验证在项目锁内
重跑。后果有两个，且都被实测过：含 manual 项的任务"锁外预跑"全废；argv 命令恒在锁内跑，
一条慢命令就会让并发会话撞锁忙（`WAIT_LIMIT_SECONDS = 5`）。
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import records, tasks  # noqa: E402


class _Ctx:
    def __init__(self, root):
        self.root = str(root)


class ManualStartVerificationDigestTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        subprocess.run(["git", "init", "-q"], cwd=str(self.root), check=True, capture_output=True)
        subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "i"],
                       cwd=str(self.root), check=True, capture_output=True, env=env)

    def tearDown(self):
        self._tmp.cleanup()

    def _plan(self):
        return {"verifications": [
            {"id": "v-manual", "consume_at": "start",
             "invocation": {"kind": "manual", "criterion": "人确认入口可跑"}},
            {"id": "v-argv", "consume_at": "start",
             "invocation": {"kind": "argv", "argv": ["true"]}},
        ]}

    def test_manual_item_carries_definition_digest(self):
        plan = self._plan()
        results = tasks._run_start_verifications(_Ctx(self.root), {"plan": plan})
        by_id = {item["verification_id"]: item for item in results}
        manual = by_id["v-manual"]
        self.assertEqual(manual["status"], "human_required")
        self.assertIn("definition_digest", manual,
                      "manual 项缺摘要 → 锁内复核恒判过期 → 整组在锁内重跑")
        self.assertEqual(manual["definition_digest"],
                         records.plain_digest(plan["verifications"][0]))

    def test_manual_and_argv_both_survive_the_lock_in_digest_check(self):
        """锁内复核的判据：每条结果的摘要都等于当前声明的摘要。"""
        plan = self._plan()
        results = tasks._run_start_verifications(_Ctx(self.root), {"plan": plan})
        current = {item["id"]: records.plain_digest(item) for item in plan["verifications"]}
        stale = [item for item in results
                 if item.get("definition_digest") != current.get(item.get("verification_id"))]
        self.assertEqual(stale, [], f"锁内会重跑整组：{stale}")

    def test_manual_to_argv_flip_is_detected(self):
        """证据核验只查 vid 不查 kind：翻转后摘要必须变，否则旧结果会被沿用。"""
        manual = {"id": "v1", "consume_at": "start",
                  "invocation": {"kind": "manual", "criterion": "人确认"}}
        argv = {"id": "v1", "consume_at": "start",
                "invocation": {"kind": "argv", "argv": ["true"]}}
        self.assertNotEqual(records.plain_digest(manual), records.plain_digest(argv))


if __name__ == "__main__":
    unittest.main()
