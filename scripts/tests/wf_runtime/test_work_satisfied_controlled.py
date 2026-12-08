"""同一文件、双方都在途：先归档方的受控提交是后归档方的可观察成果（不阻断）。

防的失败：A/B 都在途且都改同一文件，A 先归档提交整文件后，B 的交付集里不再有这条
未提交路径，`task.work-satisfied` 报“没有交付物”——并行会话的正常推进被当成缺失。
机制只把“带 `wf-task` trailer、触及本任务批准触碰面的提交”作为成果事实放行；
无 trailer 的外部提交、面外路径的提交仍按原判据拒绝（不借这条放宽外部变更核对）。
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402


def _run(root, *args):
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *args],
                   cwd=root, check=True, capture_output=True)


class WorkSatisfiedControlledCommitTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        _run(self.root, "init", "-q")
        (self.root / "src").mkdir()
        (self.root / "src" / "x.py").write_text("x = 1\n", encoding="utf-8")
        _run(self.root, "add", ".")
        _run(self.root, "commit", "-qm", "base")
        self.base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root,
                                   capture_output=True, text=True, check=True).stdout.strip()
        self._write_task("A")
        self._write_task("B")

    def _write_task(self, task_id):
        directory = self.root / ".wf" / "tasks" / f"{task_id}-demo"
        directory.mkdir(parents=True, exist_ok=True)
        task = {
            "id": task_id,
            "title": task_id,
            "status": "in_progress",
            "phase": "execute",
            "plan": {"version": "v1", "touch_paths": ["src/x.py"]},
            "entry_snapshot": {"touch_paths": ["src/x.py"]},
            "baseline_head": self.base,
        }
        (directory / "task.json").write_text(json.dumps(task), encoding="utf-8")

    def _ctx(self):
        return SimpleNamespace(root=str(self.root), debug_threshold=lambda: 3)

    def _commit(self, path, content, trailer=None, message="change"):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        _run(self.root, "add", path)
        body = message if not trailer else f"{message}\n\nwf-task: {trailer}"
        _run(self.root, "commit", "-qm", body)

    def test_other_controlled_commit_counts_as_artifact(self):
        self._commit("src/x.py", "x = 2\n", trailer="A", message="wf: work A")
        task = tasks.load_task(self.root, "B")
        ok, code, facts = tasks.work_satisfied_fact(self._ctx(), task)
        self.assertTrue(ok, (code, facts))
        self.assertEqual(facts["mode"], "committed_by_other_task")
        self.assertEqual(facts["paths"], ["src/x.py"])
        self.assertEqual(facts["commits"][0]["task"], "A")
        self.assertTrue(facts["commits"][0]["commit"])

    def test_external_commit_without_trailer_does_not_count(self):
        self._commit("src/x.py", "x = 2\n", message="manual change")
        task = tasks.load_task(self.root, "B")
        ok, code, _facts = tasks.work_satisfied_fact(self._ctx(), task)
        self.assertFalse(ok)
        self.assertEqual(code, "WF_CHECK_FAILED")

    def test_out_of_surface_controlled_commit_does_not_count(self):
        self._commit("other.py", "y = 1\n", trailer="A", message="wf: work A")
        task = tasks.load_task(self.root, "B")
        ok, code, _facts = tasks.work_satisfied_fact(self._ctx(), task)
        self.assertFalse(ok)
        self.assertEqual(code, "WF_CHECK_FAILED")


if __name__ == "__main__":
    unittest.main()
