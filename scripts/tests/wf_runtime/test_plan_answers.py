"""plan-q 批量作答：人答一轮，入口展开成决定条目（P2）。

防的失败：PRD 每个 plan-q-<n> 要一条六字段 Decision，人答“1 是、2 否”后 AI 要手写
N 份 JSON。`--plan-answers` 接受紧凑 map/array，入口按同一批来源展开；未知编号拒绝。
"""

import json
import re
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import records, tasks  # noqa: E402

PRD_BODY = """# 标题

## 目标

g

plan-q-1：是否接受方案 A？
plan-q-2：是否保留旧接口？

## 范围与触碰面

s

## 方案说明

a

## 不做项

n

## 机读块

<!-- wf-plan:v1 -->
```json
{
  "schema_version": 1,
  "complexity": "light",
  "tdd": false,
  "touch_paths": ["pkg/a.py"],
  "acceptance": [{"id": "a1", "statement": "s", "verification_ids": ["v1"]}],
  "verifications": [{"id": "v1", "invocation": {"kind": "argv", "argv": ["true"]},
                     "cwd": ".", "input_refs": [], "required": true, "consume_at": "check"}]
}
```
"""


class PlanAnswersTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.task_id = "t1-" + uuid.uuid4().hex[:8]
        self.task_dir = self.root / ".wf" / "tasks" / self.task_id
        self.task_dir.mkdir(parents=True)
        records.write_json(self.task_dir / "task.json",
                           {"id": self.task_id, "title": "t", "status": "not_started",
                            "phase": "plan", "revision": 1, "plan": {"complexity": "light"}})
        for name in ("design.md", "implement.md"):
            tpl = (REPO / "docs" / "workflows" / "wf" / "payload" / "templates"
                   / "task" / name)
            text = re.sub(r"\{\{WF_REQUIRED:[^}]+\}\}", "x", tpl.read_text(encoding="utf-8"))
            (self.task_dir / name).write_text(text.replace("__WF_REQUIRED__", "x"),
                                              encoding="utf-8")
        (self.task_dir / "prd.md").write_text(PRD_BODY, encoding="utf-8")

    def _ctx(self):
        from types import SimpleNamespace

        key = "k" * 16
        holder = {"session": "s", "generation": 1}

        def require_held(task=None, strict=True):
            return None, holder

        ctx = SimpleNamespace(root=str(self.root), require_held=require_held,
                              debug_threshold=lambda: 3,
                              rule_version=lambda: "test-rule",
                              key=lambda: key,
                              session=lambda required=False: {"session_id": key},
                              inputs=lambda: {})
        records.write_json(self.root / ".wf" / "session-bindings" / f"{key}.json",
                           {"session_key": key,
                            "object": {"kind": "task", "id": self.task_id}})
        return ctx

    def _call(self, argv):
        with mock.patch.object(tasks, "_require_instance_match", return_value=None):
            return tasks.cmd_task_approve(self._ctx(), _Args(argv))

    def test_batch_answers_expand_and_approve(self):
        draft = self._call(["--task", self.task_id, "--draft", "--out", "approve.json"])
        answers = self.root / "answers.json"
        answers.write_text(json.dumps({
            "prd_digest": draft["facts"]["draft"][0]["object_digest"],
            "plan-q-1": {"choice": "是", "reason": "接受推荐"},
            "plan-q-2": "否",
        }, ensure_ascii=False), encoding="utf-8")
        result = self._call(["--task", self.task_id,
                             "--from-draft", str(self.root / draft["facts"]["path"]),
                             "--plan-answers", str(answers),
                             "--quote", "1 是、2 否", "--source", "human:test"])
        self.assertEqual(result["code"] if isinstance(result, dict) else result, "WF_OK")
        stored = records.load_json(self.task_dir / "task.json")
        subjects = [item.get("subject") for item in
                    ((stored.get("execution") or {}).get("human_decisions") or [])]
        self.assertIn("plan-q-1", subjects)
        self.assertIn("plan-q-2", subjects)

    def test_empty_choice_is_rejected(self):
        draft = self._call(["--task", self.task_id, "--draft", "--out", "approve.json"])
        answers = self.root / "answers.json"
        answers.write_text(json.dumps({
            "prd_digest": draft["facts"]["draft"][0]["object_digest"],
            "plan-q-1": ""}), encoding="utf-8")
        with self.assertRaises(tasks.TaskError) as caught:
            self._call(["--task", self.task_id,
                        "--from-draft", str(self.root / draft["facts"]["path"]),
                        "--plan-answers", str(answers),
                        "--quote", "是", "--source", "human:test"])
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")

    def test_wrong_prd_digest_is_rejected(self):
        draft = self._call(["--task", self.task_id, "--draft", "--out", "approve.json"])
        answers = self.root / "answers.json"
        answers.write_text(json.dumps({
            "prd_digest": "sha256:" + "0" * 64,
            "plan-q-1": "是"}), encoding="utf-8")
        with self.assertRaises(tasks.TaskError) as caught:
            self._call(["--task", self.task_id,
                        "--from-draft", str(self.root / draft["facts"]["path"]),
                        "--plan-answers", str(answers),
                        "--quote", "是", "--source", "human:test"])
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")

    def test_unknown_question_is_rejected(self):
        draft = self._call(["--task", self.task_id, "--draft", "--out", "approve.json"])
        answers = self.root / "answers.json"
        answers.write_text(json.dumps({
            "prd_digest": draft["facts"]["draft"][0]["object_digest"],
            "plan-q-9": "是"}), encoding="utf-8")
        with self.assertRaises(tasks.TaskError) as caught:
            self._call(["--task", self.task_id,
                        "--from-draft", str(self.root / draft["facts"]["path"]),
                        "--plan-answers", str(answers),
                        "--quote", "是", "--source", "human:test"])
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")


class _Args:
    def __init__(self, argv):
        self._argv = list(argv)

    def value(self, flag, default=None):
        if flag in self._argv:
            return self._argv[self._argv.index(flag) + 1]
        return default

    def flag(self, name):
        return name in self._argv


if __name__ == "__main__":
    unittest.main()
