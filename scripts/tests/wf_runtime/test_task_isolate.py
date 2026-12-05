"""框架缺陷隔离态（2026-12-05，批 5 / 设计稿 §4.5）。

防的失败（dogfood 实测）：框架把任务卡死时，任务不能推进、不能归档、不能改框架——
6 小时的业务任务变成改框架（新增三个 review 命令）。本节给这条死路一个**可恢复**出口。

四要素与边界（缺一即拒）：
① 阻塞源证据 ② 偏离补丁在项目树外 ③ 人的决定 ④ 隔离态不是终态
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, tasks  # noqa: E402

TASK_ID = "2026-11111111111111111111111111111111"


class _Ctx:
    def __init__(self, root):
        self.root = str(root)

    def key(self, required=True):
        return "sess-A"

    def session(self, required=True):
        return {"provider": "wf", "source": "auto", "instance_id": "inst-1"}

    def platforms(self):
        return []

    def require_held(self, *, task=None, run=None):
        return {}, {"kind": "session", "id": "sess-A", "generation": 0,
                    "scope": {"object": None, "preparation": None}, "synthetic": True}


class TaskIsolateTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.outside = Path(tempfile.mkdtemp(prefix="wf-dev-"))   # 项目树外
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        subprocess.run(["git", "init", "-q"], cwd=str(self.root), check=True, capture_output=True)
        subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "i"],
                       cwd=str(self.root), check=True, capture_output=True, env=env)
        (self.root / ".wf" / "tasks").mkdir(parents=True)
        (self.root / ".wf" / "install").mkdir(parents=True)
        (self.root / ".wf" / "install" / "installation.json").write_text(
            json.dumps({"schema_version": 1, "platforms": ["codex"], "assets": [], "version": "0"}),
            encoding="utf-8")
        task = tasks.new_task_record("ordinary", "隔离用例")
        task.update({"id": TASK_ID, "status": "in_progress", "phase": "check"})
        directory = self.root / ".wf" / "tasks" / tasks.dir_name(TASK_ID, task["title"])
        directory.mkdir(parents=True, exist_ok=True)
        tasks.save_task(str(self.root), str(directory), task)
        (self.root / ".wf" / "session-bindings").mkdir(parents=True, exist_ok=True)
        (self.root / ".wf" / "session-bindings" / "sess-A.json").write_text(json.dumps(
            {"object": {"kind": "task", "id": TASK_ID}, "instance_id": "inst-1"}), encoding="utf-8")
        self.patch = self.outside / "deviation.patch"
        self.patch.write_text("--- a\n+++ b\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()
        import shutil
        shutil.rmtree(self.outside, True)

    def _decision(self, choice, name="d.json"):
        path = self.root / name
        path.write_text(json.dumps([{"source": "human:test", "at": "2026-12-05T00:00:00Z",
                                     "subject": f"{choice} {TASK_ID}", "object_digest": "",
                                     "choice": choice, "reason": "测试"}]),
                        encoding="utf-8")
        return str(path)

    def _run(self, *argv):
        return tasks.cmd_task_isolate(_Ctx(self.root), cli.Args(list(argv)))

    def _task(self):
        return tasks.load_task(str(self.root), TASK_ID)

    def test_enter_requires_evidence_and_patch(self):
        with self.assertRaises(tasks.TaskError) as caught:
            self._run("--task", TASK_ID, "--decision", self._decision("隔离"))
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")

    def test_patch_inside_project_is_rejected(self):
        inside = self.root / "dev.patch"
        inside.write_text("x", encoding="utf-8")
        with self.assertRaises(tasks.TaskError) as caught:
            self._run("--task", TASK_ID, "--decision", self._decision("隔离"),
                      "--evidence", ".wf/lib/wflib/review.py: 判定恒拒", "--patch", str(inside))
        self.assertEqual(caught.exception.code, "WF_PATH_INVALID")

    def test_enter_with_three_elements_marks_isolated(self):
        self._run("--task", TASK_ID, "--decision", self._decision("隔离"),
                  "--evidence", ".wf/lib/wflib/review.py: 判定恒拒", "--patch", str(self.patch))
        task = self._task()
        self.assertIn("isolated", task)
        self.assertEqual(task["status"], "in_progress", "隔离态不是终态")
        self.assertEqual(task["isolated"]["kind"], "framework_defect")

    def test_isolated_blocks_normal_archive(self):
        self._run("--task", TASK_ID, "--decision", self._decision("隔离"),
                  "--evidence", ".wf/lib/wflib/review.py: 判定恒拒", "--patch", str(self.patch))
        with self.assertRaises(tasks.TaskError) as caught:
            tasks.cmd_archive(_Ctx(self.root), cli.Args(["--task", TASK_ID, "--draft"]))
        self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")
        self.assertIn("isolated", caught.exception.facts)

    def test_release_clears_isolation(self):
        self._run("--task", TASK_ID, "--decision", self._decision("隔离"),
                  "--evidence", ".wf/lib/wflib/review.py: 判定恒拒", "--patch", str(self.patch))
        self._run("--task", TASK_ID, "--release", "--decision", self._decision("解除隔离", "r.json"))
        self.assertNotIn("isolated", self._task())

    def test_release_on_non_isolated_task_is_refused(self):
        with self.assertRaises(tasks.TaskError) as caught:
            self._run("--task", TASK_ID, "--release", "--decision", self._decision("解除隔离"))
        self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")

    def test_status_projects_isolation_and_both_exits(self):
        self._run("--task", TASK_ID, "--decision", self._decision("隔离"),
                  "--evidence", ".wf/lib/wflib/review.py: 判定恒拒", "--patch", str(self.patch))
        text = cli.isolation_next(self._task())
        self.assertIn("task-isolate --release", text)
        self.assertIn("task-abandon", text)
        self.assertIn("不是完成", text)


if __name__ == "__main__":
    unittest.main()
