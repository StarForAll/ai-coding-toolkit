"""a.#1（2026-12-12）：裸 `task-new` 中断后重试必须续做同一任务，不建第二份。

防的失败：意图键此前用"本次将建的对象 id"，中断（`create_dir` 已完成、`write_record` 未落）
后同一条命令重试会得到新 id ⇒ 找不到原意图 ⇒ 建出重复任务。现在键按**请求内容身份**
（kind/title/template/request-id）分，重试必然命中同一意图；幂等边界不变——只有显式
`--request-id` 才按任务记录幂等，裸调用在创建成功后重跑仍是新请求。
"""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli, session as session_mod, tasks  # noqa: E402


class BareTaskNewRetryTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        template = self.root / ".wf" / "templates" / "task"
        template.mkdir(parents=True)
        (template / "prd.md").write_text("# t\n", encoding="utf-8")
        self.template = str(template)
        self.ctx = SimpleNamespace(root=str(self.root), key=lambda: "s1",
                                   session=lambda required=False: {"provider": "wf"},
                                   platforms=lambda: [])

    def tearDown(self):
        self._tmp.cleanup()

    def _intent_key(self, title="中断任务"):
        digest = tasks._task_request_digest(
            "initialize", title, self.template, None)
        return f"{tasks.CREATE_SESSION_KEY}:{digest[:16]}"

    def _new(self, title="中断任务"):
        return tasks.cmd_task_new(self.ctx, cli.Args(["--kind", "initialize", "--title", title]))

    def test_retry_after_interruption_resumes_the_same_task(self):
        real_step = tasks._ensure_creation_step
        calls = {"write_record": 0}

        def interrupt_once(ctx, key, action, step, task_id):
            if step == "write_record":
                calls["write_record"] += 1
                if calls["write_record"] == 1:
                    raise tasks.TaskError("WF_PERSISTENCE_FAILED",
                                          {"reason": "simulated interruption", "step": step})
            return real_step(ctx, key, action, step, task_id)

        with mock.patch.object(tasks, "_ensure_creation_step", side_effect=interrupt_once):
            with self.assertRaises(tasks.TaskError):
                self._new()
        intent = session_mod.load_pending_action(str(self.root), self._intent_key())
        self.assertIsNotNone(intent, "中断后必须留下可续做的创建意图")
        target = {item.get("kind"): item.get("id") for item in intent.get("targets") or []
                  if isinstance(item, dict)}["task"]

        result = self._new()
        self.assertEqual(result["facts"]["task_id"], target, f"重试必须续做同一任务：{result}")
        self.assertTrue(result["facts"].get("resumed"), result["facts"])
        self.assertIsNone(tasks._pending_create_intent(self.ctx, self._intent_key()))
        # 目录只有一个任务
        dirs = [name for name in (self.root / ".wf" / "tasks").iterdir() if not name.name.startswith(".")]
        self.assertEqual(len(dirs), 1, dirs)

    def test_success_leaves_no_intent_and_explicit_request_is_idempotent(self):
        """创建成功后意图已清（裸调用重跑仍是新请求）；显式 `--request-id` 才按记录幂等。"""
        self._new("同名任务")
        self.assertIsNone(tasks._pending_create_intent(self.ctx, self._intent_key("同名任务")))

        # 自举任务全项目唯一（在途即拒），幂等性在独立项目根上核。
        with tempfile.TemporaryDirectory() as other:
            root = Path(other)
            template = root / ".wf" / "templates" / "task"
            template.mkdir(parents=True)
            (template / "prd.md").write_text("# t\n", encoding="utf-8")
            ctx = SimpleNamespace(root=str(root), key=lambda: "s1",
                                  session=lambda required=False: {"provider": "wf"},
                                  platforms=lambda: [])

            def with_request():
                return tasks.cmd_task_new(ctx, cli.Args([
                    "--kind", "initialize", "--title", "幂等任务", "--request-id", "req-1"]))

            first = with_request()
            dup = with_request()
            self.assertEqual(first["facts"]["task_id"], dup["facts"]["task_id"])
            self.assertTrue(dup["facts"].get("resumed"))


if __name__ == "__main__":
    unittest.main()
