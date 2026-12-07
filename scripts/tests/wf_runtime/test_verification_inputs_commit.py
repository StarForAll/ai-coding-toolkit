"""验证输入的提交面事实（问题：Check 可以靠最终提交里没有的改动通过）。

`verification_input_paths` 只决定锚点身份；`verification_inputs_commit_state` 回答另一个
问题：本次绿过的验证，它读的本地字节是否随交付一起进提交。控制记录与框架自有资产不算
（前者随记录组提交或按日志口径忽略，后者不由任务提交）。

区分力：删掉控制记录/框架资产的排除，`test_control_and_vendor_are_not_gaps` 即红；
把 `not_committed` 恒等于 `uncommitted`，`test_grant_closes_the_gap` 即红。
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check as check_mod  # noqa: E402
from wflib import tasks as tasks_mod  # noqa: E402


def _git(root, *args):
    return subprocess.run(["git", *args], cwd=str(root), capture_output=True, text=True,
                          check=False)


class VerificationInputCommitStateTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        _git(self.root, "init", "-q")
        _git(self.root, "config", "user.email", "tests@example.com")
        _git(self.root, "config", "user.name", "tests")
        (self.root / "caller.py").write_text("v1\n", encoding="utf-8")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "init")
        for name in ("parser.py", ".wf/tasks/t-x/notes.md", ".wf/lib/wflib/gates.py"):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("dirty\n", encoding="utf-8")
        self.task = {"id": "t-x", "status": "in_progress", "phase": "check",
                     "plan": {"verifications": [
                         {"id": "v1", "required": True,
                          "invocation": {"kind": "argv", "argv": ["true"]}, "cwd": ".",
                          "input_refs": [{"from": "project", "path": p} for p in
                                         ("parser.py", ".wf/tasks/t-x/notes.md",
                                          ".wf/lib/wflib/gates.py")]}]},
                     "execution": {}}
        (self.root / ".wf" / "tasks" / "t-x" / "task.json").write_text(
            json.dumps(self.task), encoding="utf-8")

    def _ctx(self):
        import types

        return types.SimpleNamespace(root=str(self.root))

    def test_control_and_vendor_are_not_gaps(self):
        state = check_mod.verification_inputs_commit_state(self._ctx(), self.task)
        self.assertEqual(state["uncommitted"], ["parser.py"],
                         "控制记录与框架自有资产不是交付提交的缺口")

    def test_grant_closes_the_gap(self):
        task = dict(self.task, commit_grants=[
            {"subject": ["parser.py"], "choice": "commit", "source": "human:test",
             "at": "2026-12-07T00:00:00Z", "reason": "r", "object_digest": ""}])
        state = check_mod.verification_inputs_commit_state(self._ctx(), task)
        self.assertEqual(state["uncommitted"], ["parser.py"])
        self.assertEqual(state["not_committed"], [])

    def test_ignored_declared_input_is_still_a_gap(self):
        """已声明、被 .gitignore 忽略的本地 fixture 不随提交走：按"是否在 HEAD"判，不靠 git status。"""
        (self.root / ".gitignore").write_text("local-fixture.py\n", encoding="utf-8")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "ignore")
        (self.root / "local-fixture.py").write_text("fixture\n", encoding="utf-8")
        task = dict(self.task)
        task["plan"] = {"verifications": [{
            "id": "v1", "required": True,
            "invocation": {"kind": "argv", "argv": ["true"]}, "cwd": ".",
            "input_refs": [{"from": "project", "path": "local-fixture.py"}]}]}
        state = check_mod.verification_inputs_commit_state(self._ctx(), task)
        self.assertEqual(state["uncommitted"], ["local-fixture.py"])

    def test_missing_declared_input_is_reported(self):
        """已声明输入不在工作树：事实面要报出来（验证可能回退默认样本或跳过用例）。"""
        task = dict(self.task)
        task["plan"] = {"verifications": [{
            "id": "v1", "required": True,
            "invocation": {"kind": "argv", "argv": ["true"]}, "cwd": ".",
            "input_refs": [{"from": "project", "path": "nope.py"}]}]}
        state = check_mod.verification_inputs_commit_state(self._ctx(), task)
        self.assertEqual(state["missing"], ["nope.py"])

    def test_facts_projection_is_visible(self):
        facts = check_mod._verification_input_facts(self._ctx(), self.task)
        self.assertEqual(facts["uncommitted"], ["parser.py"])
        self.assertEqual(facts["not_committed"], ["parser.py"])
        self.assertNotIn("unavailable", facts)


if __name__ == "__main__":
    unittest.main()
