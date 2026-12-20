"""开工验证的输入内容身份：锁外运行固定旧输入身份，锁内重核发现变化即不推进。

P1-3：`consume_at=start` 的验证在项目锁外执行；另一动作在它完成前改写输入时，
旧绿结果不能写进开工事实。这里钉住三件事：
- 开工结果保存 input_refs 解析结果与内容身份，摘要口径与 Check 的
  `verification_inputs_digest` 一致；
- 执行期间输入变化后，当前身份与执行前记录不同（锁内据此拒绝复用）；
- manual 保持“不执行、只登记 human_required”，同样保存输入身份。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, tasks  # noqa: E402


class StartVerificationInputIdentityTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "fixture.txt").write_text("old\n", encoding="utf-8")
        self.ctx = SimpleNamespace(root=str(self.root))

    def _verification(self, *, mutate=False, manual=False):
        if manual:
            invocation = {"kind": "manual", "criterion": "人确认"}
        else:
            script = ("from pathlib import Path; p=Path('fixture.txt'); "
                      "old=p.read_text(); assert old=='old\\n'; p.write_text('new\\n')"
                      if mutate else "pass")
            invocation = {"kind": "argv", "argv": [sys.executable, "-c", script]}
        return {
            "id": "v-start", "consume_at": "start", "required": True,
            "invocation": invocation, "cwd": ".",
            "input_refs": [{"from": "project", "path": "fixture.txt"}],
        }

    def _task(self, verification):
        return {"id": "T", "plan": {
            "acceptance": [{"id": "a1", "verification_ids": ["v-start"]}],
            "verifications": [verification],
        }}

    def test_start_result_digest_matches_check_digest_domain(self):
        verification = self._verification()
        task = self._task(verification)
        results = tasks._run_start_verifications(self.ctx, task)
        entry = results[0]
        self.assertEqual(entry["inputs_digest"],
                         check.verification_inputs_digest(self.ctx, task))
        self.assertEqual(entry["inputs"]["fixture.txt"]["cause"], None)
        self.assertEqual(entry["input_refs"][0]["path"], "fixture.txt")
        self.assertEqual(entry["input_refs"][0]["from"], "project")

    def test_input_change_during_start_run_changes_current_identity(self):
        verification = self._verification(mutate=True)
        task = self._task(verification)
        results = tasks._run_start_verifications(self.ctx, task)
        entry = results[0]
        self.assertEqual(entry["exit_code"], 0)
        self.assertEqual((self.root / "fixture.txt").read_text(encoding="utf-8"), "new\n")
        current = check.start_verification_input_state(self.ctx, task, verification)
        self.assertNotEqual(entry["inputs_digest"], current["digest"])
        self.assertNotEqual(entry["inputs_digest"],
                            check.verification_inputs_digest(self.ctx, task))

    def test_manual_keeps_human_required_and_records_input_identity(self):
        verification = self._verification(manual=True)
        task = self._task(verification)
        results = tasks._run_start_verifications(self.ctx, task)
        entry = results[0]
        self.assertEqual(entry["status"], "human_required")
        self.assertEqual(entry["kind"], "manual")
        self.assertIn("inputs_digest", entry)
        self.assertEqual(entry["inputs_digest"],
                         check.verification_inputs_digest(self.ctx, task))

    def test_missing_input_is_attributed_in_digest(self):
        (self.root / "fixture.txt").unlink()
        verification = self._verification(manual=True)
        task = self._task(verification)
        state = check.start_verification_input_state(self.ctx, task, verification)
        self.assertEqual(state["inputs"]["fixture.txt"]["cause"], "missing")
        self.assertIsNone(state["inputs"]["fixture.txt"]["digest"])


if __name__ == "__main__":
    unittest.main()
