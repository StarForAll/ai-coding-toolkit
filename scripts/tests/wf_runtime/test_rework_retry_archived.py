"""返工重试不复活已归档的 R（2026-12-01 r1 审查 R1-03）。

重试分支只认"未归档 R"：R 已归档时按固定 id 重新发布一份活动任务，造成同 id 双记录，
`task_dir` 报 duplicate，复评卡死。修复后重试识别归档记录、只补 T 侧事实。
"""

import json
import os
import sys
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, lock, tasks  # noqa: E402

TASK = "T"
REWORK = "R"


def _decision():
    return {"source": "human:owner", "at": "2026-12-01T00:00:00.000000Z", "choice": "rework",
            "subject": f"rework {TASK}", "object_digest": "", "reason": "修正导出舍入"}


class ReworkRetryArchivedTest(unittest.TestCase):
    def _root(self, archived=True):
        root = Path(tempfile.mkdtemp(prefix="wf-rework-retry-"))
        target = root / ".wf/tasks" / TASK
        target.mkdir(parents=True)
        if archived:
            archived_dir = root / ".wf/tasks/archive/2026-12" / REWORK
            archived_dir.mkdir(parents=True)
            (archived_dir / "task.json").write_text(json.dumps({
                "schema_version": 1, "id": REWORK, "title": REWORK, "rework_of": TASK,
                "status": "archived", "terminal": "normal", "prerequisites": [],
            }), encoding="utf-8")
        task = {"schema_version": 1, "id": TASK, "title": "导出", "phase": "execute",
                "status": "in_progress", "paused": True, "suspended": True,
                "prerequisites": [], "action": {"id": "a", "state": "done",
                                                "kind": "task.rework",
                                                "inputs": {"rework": REWORK,
                                                           "decision": _decision()}}}
        (target / "task.json").write_text(json.dumps(task), encoding="utf-8")
        return root, target

    def _run(self, root, target):
        object_ref = {"kind": "task", "id": TASK}
        holder = {"kind": "session", "id": "S", "scope": {"object": object_ref}}
        ctx = SimpleNamespace(root=root, key=lambda: "S", writer=lambda: {"state": "idle"},
                              platforms=lambda: [],
                              session=lambda **kw: {"provider": "wf", "instance_id": "I"})
        args = cli.Args(["--task", TASK, "--decision", "human.json"])

        def publish(_ctx, directory, _staging, _template, rework):
            os.makedirs(directory, exist_ok=True)
            (Path(directory) / "task.json").write_text(json.dumps(rework), encoding="utf-8")

        def finish(_ctx, _path, task, _kind, _holder, _inputs, action, evidence_refs=None):
            return dict(task, action=dict(action, state="done"))

        with patch.object(cli, "_load_decision", return_value=[dict(_decision())]), \
                patch.object(tasks, "bind_task_for_write", return_value=("task", None, holder)), \
                patch.object(tasks, "require_held_for", return_value=({}, holder)), \
                patch.object(tasks, "_require_task_dir", return_value=str(target)), \
                patch.object(lock, "acquire", lambda *a, **k: nullcontext()), \
                patch.object(tasks, "_rework_handover", lambda ctx, task, decision, rework_id: task), \
                patch.object(tasks, "_publish_task_tree", publish), \
                patch.object(tasks, "_finish_task_action", finish):
            return tasks.cmd_task_rework(ctx, args)

    def test_retry_reuses_archived_rework_without_duplicate(self):
        root, target = self._root(archived=True)
        result = self._run(root, target)
        self.assertEqual(result["code"], "WF_OK")
        self.assertTrue(result["facts"]["rework_archived"])
        self.assertEqual(result["facts"]["rework"], REWORK)
        self.assertIn(REWORK, result["facts"]["prerequisites"])
        active = [path.name for path in (root / ".wf/tasks").iterdir()
                  if path.is_dir() and path.name != "archive"]
        self.assertEqual(active, [TASK], "不得重建同 id 活动任务")
        self.assertTrue(tasks.task_dir(root, REWORK).endswith(os.path.join("archive", "2026-12", REWORK)))
        record = json.loads((target / "task.json").read_text(encoding="utf-8"))
        self.assertTrue(record["suspended"])
        self.assertEqual(record["action"]["state"], "done")
        # r2 #03：R 已归档时不得再引导绑定归档 R，也不得为不需要的交接释放写权。
        self.assertIn("task-reassess", result["next"])
        self.assertNotIn("bind R", result["next"])
        self.assertFalse(result["facts"]["released"])

    def test_fresh_intent_still_publishes_rework(self):
        root, target = self._root(archived=False)
        task = json.loads((target / "task.json").read_text(encoding="utf-8"))
        task["action"] = None
        task["suspended"] = False
        (target / "task.json").write_text(json.dumps(task), encoding="utf-8")
        result = self._run(root, target)
        self.assertEqual(result["code"], "WF_OK")
        self.assertFalse(result["facts"]["rework_archived"])
        active = [path.name for path in (root / ".wf/tasks").iterdir()
                  if path.is_dir() and path.name != "archive"]
        self.assertEqual(len(active), 2, "首次返工仍要发布 R")
        # 2026-12-08：`bind` 退为"最近对象"提示，出口直接指 R（带 `--task R` 推进）。
        self.assertIn("--task R", result["next"], "未归档 R 仍按可执行路径引导")


if __name__ == "__main__":
    unittest.main()
