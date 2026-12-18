"""任务目录名被当 `--task` 传入时的出口（2026-12-11 可用性收敛 R4）。

reviewer 曾把目录名 `<id>-<slug>` 当 `--task`，入口只回 `WF_RECORD_INVALID` + 一条 reason，
调用方要读源码才知道记录 id 是什么。现状分两档：

- **精确目录 basename**：`dispatch._normalize_task_alias` 先解析成记录 id（输入归一，不改
  `task_id` 身份、不写记录）；`tasks.load_task` 直调仍按错配抛错。
- **其他形态**（写了一半的目录名等）：`tasks.load_task` 抛 `RecordInvalid`，同时挂
  `carries_id` 与 `task_dir`（只给目录 basename，不给绝对路径）；CLI 兜底 facts 给
  `actual_id`、`task_dir` 与两条可执行 exit。
- 记录 id 仍可用；完全不存在 id 仍走 `WF_TARGET_MISSING`，不猜 `actual_id`；
  归档任务目录名同样给 `actual_id`；错误码与 `task_id` 身份都不变。
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, records, tasks  # noqa: E402

TASK_ID = "2026-" + "a" * 32
TASK_DIR = f"{TASK_ID}-demo-task"
ARCHIVED_ID = "2026-" + "b" * 32
ARCHIVED_DIR = f"{ARCHIVED_ID}-archived-task"


def _write_task(directory, task_id, title="demo"):
    directory.mkdir(parents=True)
    (directory / "task.json").write_text(
        json.dumps({"schema_version": 2, "id": task_id, "title": title, "status": "in_progress", "phase": "plan"}),
        encoding="utf-8",
    )


class TaskLookupAliasTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _write_task(self.root / ".wf/tasks" / TASK_DIR, TASK_ID)
        _write_task(self.root / ".wf/tasks/archive/2026-12" / ARCHIVED_DIR, ARCHIVED_ID)

    def tearDown(self):
        self._tmp.cleanup()

    def _run_cli(self, argv):
        out = io.StringIO()
        env = {"WF_PROJECT_ROOT": str(self.root)}
        with mock.patch.dict(os.environ, env, clear=False), \
                mock.patch.object(cli, "_maintenance_block", return_value=None), \
                mock.patch.object(cli.trellis_mod, "gate", return_value=None), \
                contextlib.redirect_stdout(out):
            cli.main(argv)
        return json.loads(out.getvalue())

    def test_record_id_still_resolves(self):
        task = tasks.load_task(str(self.root), TASK_ID)
        self.assertEqual(task["id"], TASK_ID)

    def test_exact_directory_basename_is_normalized_not_rejected(self):
        """精确目录名是输入归一（沿用上一轮），记录 id 身份不变。"""
        payload = self._run_cli(["review-status", "--task", TASK_DIR, "--json"])
        self.assertEqual(payload.get("code"), "WF_OK")
        self.assertEqual((payload.get("object") or {}).get("id"), TASK_ID)

    def test_directory_name_raises_with_actual_id_and_task_dir(self):
        with self.assertRaises(records.RecordInvalid) as caught:
            tasks.load_task(str(self.root), TASK_DIR)
        error = caught.exception
        self.assertEqual(error.carries_id, TASK_ID)
        self.assertEqual(error.task_dir, TASK_DIR)
        self.assertNotIn(str(self.root), error.task_dir)

    def test_partial_directory_name_cli_facts_carry_recovery_exit(self):
        # 写了一半的目录名（不是精确 basename）：归一路径不接，按错配拒绝。
        partial = f"{TASK_ID}-demo"
        payload = self._run_cli(["review-status", "--task", partial, "--json"])
        self.assertEqual(payload.get("code"), "WF_RECORD_INVALID")
        facts = payload.get("facts") or {}
        self.assertEqual(facts.get("actual_id"), TASK_ID)
        self.assertEqual(facts.get("task_dir"), TASK_DIR)
        exits = facts.get("exits") or []
        self.assertTrue(any(TASK_ID in item for item in exits))
        self.assertTrue(any("目录名只用于定位" in item for item in exits))

    def test_actual_id_from_facts_retries_successfully(self):
        payload = self._run_cli(["review-status", "--task", f"{TASK_ID}-demo", "--json"])
        actual = (payload.get("facts") or {}).get("actual_id")
        task = tasks.load_task(str(self.root), actual)
        self.assertEqual(task["id"], actual)

    def test_unknown_id_stays_target_missing_without_actual_id(self):
        payload = self._run_cli(["review-status", "--task", "2026-" + "f" * 32, "--json"])
        self.assertEqual(payload.get("code"), "WF_TARGET_MISSING")
        self.assertNotIn("actual_id", payload.get("facts") or {})

    def test_archived_directory_name_also_reports_actual_id(self):
        with self.assertRaises(records.RecordInvalid) as caught:
            tasks.load_task(str(self.root), ARCHIVED_DIR)
        self.assertEqual(caught.exception.carries_id, ARCHIVED_ID)
        self.assertEqual(caught.exception.task_dir, ARCHIVED_DIR)


if __name__ == "__main__":
    unittest.main()
