"""Mechanical usability regressions: task-dir alias, 4-backtick PRD fence, status window."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, review, tasks  # noqa: E402


class TaskDirAliasTest(unittest.TestCase):
    def test_exact_directory_name_resolves_to_record_id(self):
        with tempfile.TemporaryDirectory() as root:
            task_id = "2026-" + "a" * 32
            directory = Path(root) / ".wf" / "tasks" / f"{task_id}-demo"
            directory.mkdir(parents=True)
            (directory / "task.json").write_text(json.dumps({
                "id": task_id, "title": "demo", "status": "in_progress",
                "phase": "execute", "plan": {}, "run_id": None,
            }), encoding="utf-8")
            argv = cli._normalize_task_alias(root, ["status", "--task", f"{task_id}-demo", "--json"])
            self.assertEqual(argv[2], task_id)


class PlanFenceTest(unittest.TestCase):
    def test_four_backtick_fence_allows_triple_backticks_inside(self):
        text = ('<!-- wf-plan:v1 -->\n````json\n'
                '{"schema_version":1,"touch_paths":[],"acceptance":[{"id":"a1","statement":"ok","verification_ids":[]}],"verifications":[]}\n'
                '````\n')
        block, errors = tasks.parse_plan_block(text)
        self.assertEqual(errors, [])
        self.assertEqual(block["schema_version"], 1)

    def test_three_backtick_fence_still_works(self):
        text = ('<!-- wf-plan:v1 -->\n```json\n'
                '{"schema_version":1,"touch_paths":[],"acceptance":[{"id":"a1","statement":"ok","verification_ids":[]}],"verifications":[]}\n'
                '```\n')
        block, errors = tasks.parse_plan_block(text)
        self.assertEqual(errors, [])
        self.assertEqual(block["schema_version"], 1)


class StatusWindowTest(unittest.TestCase):
    def test_status_after_400_chars_is_still_found(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "review-agent.md"
            path.write_text("x" * 500 + "\n<!-- wf-review-agent:v1 status=done -->\n",
                            encoding="utf-8")
            self.assertEqual(review.read_agent_status(str(path)), "done")


if __name__ == "__main__":
    unittest.main()