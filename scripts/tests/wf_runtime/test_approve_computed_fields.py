"""批准草稿的 computed 字段：draft 时固定，正式入口只消费，不在批准时刻现算（P1）。

防的失败：人看完 A 并同意，落盘前 PRD/设计稿改成 B，批准入口按批准时刻现算摘要，
旧答复仍批准 B。正确形态是 `--draft --out` 在草稿里固定摘要/产物，正式入口核对；
手写决定缺摘要/产物仍拒绝。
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


class ApproveComputedFieldsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.task_id = "t1-" + uuid.uuid4().hex[:8]
        self.task_dir = self.root / ".wf" / "tasks" / self.task_id
        self.task_dir.mkdir(parents=True)
        self.task = {"id": self.task_id, "title": "t", "status": "not_started",
                     "phase": "plan", "revision": 1, "plan": {"complexity": "light"}}
        records.write_json(self.task_dir / "task.json", self.task)
        for name in ("design.md", "implement.md"):
            tpl = (REPO / "docs" / "workflows" / "wf" / "payload" / "templates"
                   / "task" / name)
            text = re.sub(r"\{\{WF_REQUIRED:[^}]+\}\}", "x", tpl.read_text(encoding="utf-8"))
            (self.task_dir / name).write_text(text.replace("__WF_REQUIRED__", "x"),
                                              encoding="utf-8")
        (self.task_dir / "prd.md").write_text(PRD_BODY, encoding="utf-8")

    def _ctx(self):
        from types import SimpleNamespace

        holder = {"session": "s", "generation": 1}
        key = "k" * 16

        def require_held(task=None, strict=True):
            return None, holder

        ctx = SimpleNamespace(root=str(self.root), require_held=require_held,
                              debug_threshold=lambda: 3,
                              rule_version=lambda: "test-rule",
                              key=lambda: key, session=lambda required=False: {"session_id": key},
                              inputs=lambda: {})
        records.write_json(self.root / ".wf" / "session-bindings" / f"{key}.json",
                           {"session_key": key,
                            "object": {"kind": "task", "id": self.task_id}})
        return ctx

    def _approve(self, entry):
        decision = self.root / "decision.json"
        records.write_json(decision, [entry])
        ctx = self._ctx()
        with mock.patch.object(tasks, "_require_instance_match", return_value=None):
            return tasks.cmd_task_approve(ctx, _Args(
                ["--task", self.task_id, "--decision", str(decision)]))

    def _call(self, argv):
        with mock.patch.object(tasks, "_require_instance_match", return_value=None):
            return tasks.cmd_task_approve(self._ctx(), _Args(argv))

    def _entry(self, **overrides):
        entry = {"source": "human:test", "at": records.now_str(),
                 "subject": f"approve {self.task_id}", "object_digest": "",
                 "choice": "approve", "reason": "人确认",
                 "plan": {"complexity": "light",
                          "downgrade": {"reason": "test", "evidence": "test"}}}
        entry.update(overrides)
        return entry

    def test_draft_out_fixes_digest_and_artifacts(self):
        ctx = self._ctx()
        payload = self._call(["--task", self.task_id, "--draft", "--out", "approve.json"])
        path = self.root / payload["facts"]["path"]
        self.assertTrue(path.exists())
        entry = json.loads(path.read_text(encoding="utf-8"))[0]
        self.assertTrue(entry["object_digest"].startswith("sha256:"))
        self.assertTrue(any(Path(item).name == "prd.md" for item in entry["artifacts"]))
        # 正式入口只消费草稿固定值；从草稿转录应通过。
        ctx = self._ctx()
        result = self._call(["--task", self.task_id, "--from-draft", str(path),
                             "--quote", "同意", "--source", "human:test"])
        self.assertEqual(result["code"] if isinstance(result, dict) else result, "WF_OK")

    def test_missing_digest_is_rejected(self):
        with self.assertRaises(tasks.TaskError) as caught:
            self._approve(self._entry(object_digest=""))
        self.assertEqual(caught.exception.code, "WF_APPROVAL_MISSING")
        self.assertIn("--draft --out", json.dumps(caught.exception.facts, ensure_ascii=False))

    def test_missing_artifacts_is_rejected(self):
        text, digest = tasks.read_prd_bytes(self.root, self.task)
        with self.assertRaises(tasks.TaskError) as caught:
            self._approve(self._entry(object_digest=digest))
        self.assertEqual(caught.exception.code, "WF_APPROVAL_MISSING")

    def test_wrong_digest_is_rejected(self):
        with self.assertRaises(tasks.TaskError) as caught:
            self._approve(self._entry(object_digest="sha256:" + "0" * 64))
        self.assertEqual(caught.exception.code, "WF_APPROVAL_MISSING")

    def test_draft_out_refuses_overwrite_without_force(self):
        ctx = self._ctx()
        self._call(["--task", self.task_id, "--draft", "--out", "approve.json"])
        with self.assertRaises(tasks.TaskError) as caught:
            self._call(["--task", self.task_id, "--draft", "--out", "approve.json"])
        self.assertEqual(caught.exception.code, "WF_USAGE_INVALID")  # 草稿已存在属用法问题，不是记录损坏
        self._call(["--task", self.task_id, "--draft", "--out", "approve.json", "--force"])

    def test_draft_out_outside_allowed_roots_is_rejected(self):
        with self.assertRaises(tasks.TaskError) as caught:
            self._call(["--task", self.task_id, "--draft", "--out", "../outside.json"])
        self.assertEqual(caught.exception.code, "WF_PATH_INVALID")

    def test_draft_out_cannot_target_authoritative_record(self):
        with self.assertRaises(tasks.TaskError) as caught:
            self._call(["--task", self.task_id, "--draft", "--out", "task.json", "--force"])
        self.assertEqual(caught.exception.code, "WF_PATH_INVALID")

    def test_draft_out_cannot_target_authorization_or_review(self):
        for target in ("authorization-record.json", "review/round-1/review-x.md"):
            with self.assertRaises(tasks.TaskError) as caught:
                self._call(["--task", self.task_id, "--draft", "--out", target, "--force"])
            self.assertEqual(caught.exception.code, "WF_PATH_INVALID")

    def test_draft_out_directory_target_is_rejected(self):
        with self.assertRaises(tasks.TaskError) as caught:
            self._call(["--task", self.task_id, "--draft", "--out", "."])
        self.assertEqual(caught.exception.code, "WF_PATH_INVALID")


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
