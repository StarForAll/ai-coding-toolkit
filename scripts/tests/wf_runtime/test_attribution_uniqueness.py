"""任务归属唯一性（设计稿 §4.2：一个提交至多归属一个任务）。

历史缺口：`task-attribute` 只向当前任务追加记录，不做跨任务查重；同一个无 trailer 提交
可被两个任务各归属一次，两个任务都把它算进交付面。现在入口在追加前核对全库归属
（活动区 + 归档区），冲突给 `WF_SEMANTIC_DECISION` 并指名现归属任务与目录，不并存两份裁决。
"""

import contextlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import lock as lock_mod  # noqa: E402
from wflib import tasks  # noqa: E402

TASK_A = "2026-12-11-" + "a" * 32
TASK_B = "2026-12-11-" + "b" * 32


def _git(root, *args):
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *args],
                   cwd=root, check=True, capture_output=True)


def _task_record(task_id, title):
    return {"id": task_id, "title": title, "status": "in_progress", "phase": "execute",
            "attribution": {"decisions": [], "inherited": []}}


def _write_task(root, task_id, slug, record=None):
    directory = Path(root) / ".wf/tasks" / f"{task_id}-{slug}"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "task.json").write_text(
        json.dumps(record or _task_record(task_id, slug)), encoding="utf-8")
    return directory


def _args(task_id, commit):
    args = mock.Mock()
    args.value.side_effect = lambda name: {
        "--task": task_id, "--commit": commit, "--decision": None, "--out": None,
    }.get(name)
    args.flag.side_effect = lambda name: False
    return args


class AttributionUniquenessTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _git(self.root, "init", "-q")
        (self.root / "a.txt").write_text("base\n", encoding="utf-8")
        _git(self.root, "add", ".")
        _git(self.root, "commit", "-qm", "base")
        (self.root / "b.txt").write_text("work\n", encoding="utf-8")
        _git(self.root, "add", ".")
        _git(self.root, "commit", "-qm", "work without trailer")
        self.commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root,
                                     check=True, capture_output=True, text=True).stdout.strip()
        _write_task(self.root, TASK_A, "alpha")
        _write_task(self.root, TASK_B, "beta")

    def tearDown(self):
        self._tmp.cleanup()

    def _attribute(self, task_id):
        ctx = mock.Mock()
        ctx.root = str(self.root)
        with mock.patch.object(tasks, "write_scope"), \
                mock.patch.object(lock_mod, "acquire", return_value=contextlib.nullcontext(None)), \
                mock.patch.object(tasks, "action_holder", return_value=(None, None)):
            return tasks.cmd_task_attribute(ctx, _args(task_id, self.commit))

    def _claim(self, task_id, slug):
        directory = self.root / ".wf/tasks" / f"{task_id}-{slug}"
        record = json.loads((directory / "task.json").read_text(encoding="utf-8"))
        record["attribution"]["decisions"].append(
            {"commit": self.commit, "decision": "attributed", "source": "ai:test"})
        (directory / "task.json").write_text(json.dumps(record), encoding="utf-8")

    def test_unclaimed_commit_has_no_owner(self):
        self.assertIsNone(tasks.attribution_owner(str(self.root), self.commit))

    def test_owner_is_reported_and_excludable(self):
        self._claim(TASK_A, "alpha")
        self.assertEqual(tasks.attribution_owner(str(self.root), self.commit),
                         {"task": TASK_A, "dir": f"{TASK_A}-alpha"})
        self.assertIsNone(tasks.attribution_owner(str(self.root), self.commit,
                                                  exclude_task_id=TASK_A))

    def test_second_task_attribution_is_rejected_with_owner_facts(self):
        self._claim(TASK_A, "alpha")
        with self.assertRaises(tasks.TaskError) as caught:
            self._attribute(TASK_B)
        error = caught.exception
        self.assertEqual(error.code, "WF_SEMANTIC_DECISION")
        self.assertEqual(error.facts.get("owner_task"), TASK_A)
        self.assertEqual(error.facts.get("owner_dir"), f"{TASK_A}-alpha")
        self.assertTrue(error.facts.get("exits"))

    def test_decision_choice_and_binding_are_strict(self):
        import pathlib
        base_args = {
            "--task": TASK_A, "--commit": self.commit, "--out": None,
        }
        for payload in (
            {"source": "human:t", "at": "2026-12-29T00:00:00Z", "task": TASK_A,
             "commit": self.commit, "subject": "x", "choice": "rejected", "reason": "不同意"},
            {"source": "human:t", "at": "2026-12-29T00:00:00Z", "task": TASK_B,
             "commit": self.commit, "subject": "x", "choice": "attributed", "reason": "错对象"},
            {"source": "human:t", "at": "2026-12-29T00:00:00Z", "task": TASK_A,
             "commit": "0" * 40, "subject": "x", "choice": "attributed", "reason": "错提交"},
        ):
            fpath = pathlib.Path(self.root) / f"attr-{len(payload)}{len(str(payload))}.json"
            fpath.write_text(json.dumps(payload), encoding="utf-8")
            values = dict(base_args, **{"--decision": str(fpath)})
            args = mock.Mock()
            args.value.side_effect = lambda name: values.get(name)
            args.flag.side_effect = lambda name: False
            ctx = mock.Mock()
            ctx.root = str(self.root)
            with self.assertRaises(tasks.TaskError) as caught:
                with mock.patch.object(tasks, "write_scope"), \
                        mock.patch.object(lock_mod, "acquire", return_value=contextlib.nullcontext(None)), \
                        mock.patch.object(tasks, "action_holder", return_value=(None, None)):
                    tasks.cmd_task_attribute(ctx, args)
            self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
            record = json.loads((pathlib.Path(self.root) / ".wf/tasks" /
                                 f"{TASK_A}-alpha" / "task.json").read_text(encoding="utf-8"))
            self.assertEqual(record.get("attribution", {}).get("decisions"), [])

    def test_short_hash_is_not_a_commit_identity(self):
        """归属只认完整提交号；短号不做前缀兼容，不构成归属。"""
        short = subprocess.run(["git", "rev-parse", "--short=7", self.commit], cwd=self.root,
                               check=True, capture_output=True, text=True).stdout.strip()
        self.assertTrue(self.commit.startswith(short))
        self.assertLess(len(short), 40)
        directory = self.root / ".wf/tasks" / f"{TASK_A}-alpha"
        record = json.loads((directory / "task.json").read_text(encoding="utf-8"))
        record["attribution"]["decisions"].append(
            {"commit": short, "decision": "attributed", "source": "ai:legacy"})
        (directory / "task.json").write_text(json.dumps(record), encoding="utf-8")
        self.assertIsNone(tasks.attribution_owner(str(self.root), self.commit))
        self.assertFalse(tasks._commit_identity_matches(short, self.commit))
        self.assertTrue(tasks._commit_identity_matches(self.commit, self.commit))

    def test_archived_owner_still_blocks_new_attribution(self):
        archived = self.root / ".wf/tasks/archive/2026-12" / f"{TASK_A}-alpha"
        archived.parent.mkdir(parents=True)
        (self.root / ".wf/tasks" / f"{TASK_A}-alpha").rename(archived)
        record = json.loads((archived / "task.json").read_text(encoding="utf-8"))
        record["status"] = "archived"
        record["attribution"]["decisions"].append(
            {"commit": self.commit, "decision": "attributed", "source": "ai:test"})
        (archived / "task.json").write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaises(tasks.TaskError) as caught:
            self._attribute(TASK_B)
        self.assertEqual(caught.exception.facts.get("owner_task"), TASK_A)


if __name__ == "__main__":
    unittest.main()
