"""已有成果复用：路径在批准触碰面内、存在且摘要未变即可过 work-satisfied（P2）。

防的失败：上游已修复或项目已有合格 LICENSE，只要本任务没有新增交付就被
`task.work-satisfied` 挡住，激励无意义改动。复用是 AI 在授权内的声明，Check 仍按
批准验收/验证逐条核；路径越界或内容变化仍拒绝。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, records, tasks  # noqa: E402


class WorkReuseTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.task_dir = self.root / ".wf" / "tasks" / "t1"
        self.task_dir.mkdir(parents=True)
        (self.root / "LICENSE").write_text("MIT\n", encoding="utf-8")
        self.task = {"id": "t1", "title": "t", "status": "in_progress", "phase": "execute",
                     "plan": {"version": "v1", "touch_paths": ["LICENSE"]},
                     "entry_snapshot": {"touch_paths": ["LICENSE"]},
                     "execution": {}}
        records.write_json(self.task_dir / "task.json", self.task)

    def _ctx(self):
        import types

        return types.SimpleNamespace(root=str(self.root), debug_threshold=lambda: 3)

    def _write_reuse(self, data):
        path = self.root / "reuse.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return str(path)

    def test_existing_artifact_satisfies(self):
        task = records.load_json(self.task_dir / "task.json")
        task = tasks._record_reuse(self._ctx(), str(self.task_dir), task,
                                   self._write_reuse({"paths": ["LICENSE"],
                                                      "reason": "项目已有合格 LICENSE"}))
        ok, code, facts = tasks.work_satisfied_fact(self._ctx(), task)
        self.assertTrue(ok, (code, facts))
        self.assertEqual(facts["mode"], "reuse")
        self.assertIn("LICENSE", check.content_paths(self._ctx(), task))

    def test_outside_touch_paths_is_rejected(self):
        task = records.load_json(self.task_dir / "task.json")
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._record_reuse(self._ctx(), str(self.task_dir), task,
                                self._write_reuse({"paths": ["src/other.py"]}))
        self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")

    def test_changed_artifact_is_not_reused(self):
        task = records.load_json(self.task_dir / "task.json")
        task = tasks._record_reuse(self._ctx(), str(self.task_dir), task,
                                   self._write_reuse({"paths": ["LICENSE"]}))
        (self.root / "LICENSE").write_text("Apache\n", encoding="utf-8")
        ok, code, _facts = tasks.work_satisfied_fact(self._ctx(), task)
        self.assertFalse(ok)
        self.assertEqual(code, "WF_CHECK_FAILED")


if __name__ == "__main__":
    unittest.main()
