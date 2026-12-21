"""R1/R2：`run create` 的中断续做顺序，与终态重入的"补释放写权"假事实（2026-12-12，阶段 B）。

防的失败（`12-12-wf-mechanism-subtraction` 阶段 A 证据）：

1. **死路**：写实例记录与清除创建意图之间中断时，重试先命中"同一创建输入已有在途实例"
   （`WF_TARGET_COLLISION`），于是入口给的"重入续做"永远不可执行。现在中断续做先于判重，
   且"记录已落盘、意图未清"的分支只核后置、**不重写记录**（游标可能已推进）。
2. **陈旧意图**：目标实例已终态后，残留意图不得继续阻塞新创建。
3. **假事实**：终态重入曾回显"写权已补释放"，但写权记录已退役、没有任何写者；
   现在只核终态与持久化结果，不读旧 holder、不写释放事实。
"""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
PAYLOAD = REPO / "docs" / "workflows" / "wf" / "payload"
sys.path.insert(0, str(PAYLOAD / "lib"))

from wflib import actions, cli, records, runs, session as session_mod  # noqa: E402

SID = "sess-create-resume"
MARKER = "<!-- wf-definition:v1 -->"

STEP = {
    "id": "change", "type": "task", "title": "实施变更", "task_kind": "ordinary",
    "inputs": [{"from": "input", "name": "request"}], "outputs": [], "required": True, "skip": None,
    "human_points": [{"id": "approve-plan", "question": "是否批准当前规划？"}],
    "goal": "完成获批变更", "acceptance": ["验收通过"],
    "actions": [{"id": "work", "text": "实现并验证", "inputs": [], "outputs": [],
                 "required": True, "skip": None, "human_points": []}],
    "verifications": [{"id": "task-check", "source": "current_plan",
                       "established_by": {"kind": "current_task"},
                       "stored_in": {"kind": "task_plan", "verification_id": "task-check"},
                       "consume_at": "check"}],
}


def _definition_text():
    doc = {
        "format_version": 1, "workflow_id": "bounded-change", "content_version": 1,
        "purpose": "完成一个已限定范围的变更", "applicability": "已有项目基线与配置",
        "inputs": {"request": {"type": "text", "required": True, "description": "人的变更要求"}},
        "steps": [STEP], "completion": ["change 对应任务正常归档"],
    }
    body = json.dumps(doc, ensure_ascii=False, indent=2)
    return f"{MARKER}\n```json\n{body}\n```\n\n# 说明\n"


class _CreateFixture(unittest.TestCase):
    """最小项目根：定义文件 + creation + 人签授权（临时目录，非 Git 仓库）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / ".wf" / "user-workflows").mkdir(parents=True)
        text = _definition_text()
        (self.root / ".wf" / "user-workflows" / "bounded-change.md").write_text(
            text, encoding="utf-8")
        self.digest = "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()
        self.creation = {"definition_id": "bounded-change", "definition_digest": self.digest,
                         "inputs": {"request": "改 X"}, "steps": {"change": "applicable"}}
        self.creation_path = str(self.root / "creation.json")
        records.write_json(self.creation_path, self.creation)
        self.auth_path = str(self.root / "authorization.json")
        records.write_json(self.auth_path, {
            "source": "human:test", "at": records.now_str(),
            "subject": "创建实例 bounded-change",
            "object_digest": runs.creation_digest(self.creation),
            "choice": "创建实例", "reason": "测试",
        })
        # 创建意图的侧车键按创建输入身份隔离（不是会话键）。
        self.intent_key = f"run-create:{runs.creation_digest(self.creation)}"
        self.ctx = SimpleNamespace(
            root=str(self.root), key=lambda: SID,
            writer=lambda: {"state": "idle"},
            session=lambda required=False: {"provider": "wf", "source": "test"},
            platforms=lambda: ["dsh"])

    def tearDown(self):
        self._tmp.cleanup()

    def _create(self, request_id=None):
        # 定义静态校验不属于本用例：全新项目要求首步是 initialize/bootstrap，
        # 那是定义侧规则，这里只核创建入口的顺序与续做分支。
        argv = ["--creation", self.creation_path, "--authorization", self.auth_path]
        if request_id is not None:
            argv += ["--request-id", request_id]
        with mock.patch.object(runs, "validate_definition", return_value=[]):
            return runs.create(self.ctx, cli.Args(argv))

    def _crash_after_record_write(self):
        """模拟"记录已落盘、意图未清"的中断：`complete` 在清意图之前抛。"""
        with mock.patch.object(runs, "validate_definition", return_value=[]), \
                mock.patch.object(actions, "complete",
                                  side_effect=RuntimeError("interrupted before clearing intent")):
            with self.assertRaises(RuntimeError):
                runs.create(self.ctx, cli.Args(["--creation", self.creation_path,
                                               "--authorization", self.auth_path]))

    def _pending(self):
        return session_mod.load_pending_action(str(self.root), self.intent_key)

    def _record_path(self):
        intent = self._pending() or {}
        targets = {item.get("kind"): item.get("id")
                   for item in intent.get("targets") or [] if isinstance(item, dict)}
        return self.root / ".wf" / "workflow-runs" / f"{targets['run']}.json"


class InterruptedCreateResumeTest(_CreateFixture):
    def test_pending_intent_is_read_before_the_collision_scan(self):
        """结构断言：中断续做必须先于"在途实例判重"，否则重试永远撞 TARGET_COLLISION。"""
        source = (PAYLOAD / "lib" / "wflib" / "runs.py").read_text(encoding="utf-8")
        body = source[source.index("def create(ctx, args):"):]
        body = body[:body.index("\ndef _advance_run_create")]
        self.assertLess(body.index("load_pending_action"),
                        body.index("iter_runs(ctx.root)"),
                        "create 必须先读中断意图，再做在途实例判重")

    def test_retry_after_interruption_finishes_the_same_run(self):
        self._crash_after_record_write()
        record_path = self._record_path()
        self.assertTrue(record_path.exists(), "中断点之后实例记录应已落盘")
        run_id = json.loads(record_path.read_text(encoding="utf-8"))["id"]
        # 模拟"记录已推进"：续做不得重写记录（重写会把游标退回 None）。
        record = json.loads(record_path.read_text(encoding="utf-8"))
        record["cursor"] = {"step_id": "change", "step_index": 0}
        records.write_json(str(record_path), record)

        result = self._create()

        self.assertEqual(result["code"], "WF_OK")
        self.assertEqual(result["facts"]["run"]["id"], run_id, "重试必须续做同一实例")
        self.assertIsNone(self._pending(), "续做完成后创建意图应已清除")
        kept = json.loads(record_path.read_text(encoding="utf-8"))
        self.assertEqual(kept.get("cursor"), {"step_id": "change", "step_index": 0},
                         "续做只核后置，不得覆盖已推进的游标")

    def test_stale_intent_does_not_block_a_new_run_after_terminal(self):
        self._crash_after_record_write()
        record_path = self._record_path()
        old_id = json.loads(record_path.read_text(encoding="utf-8"))["id"]
        record = json.loads(record_path.read_text(encoding="utf-8"))
        record["terminal"] = "normal"
        records.write_json(str(record_path), record)

        result = self._create()

        self.assertEqual(result["code"], "WF_OK")
        self.assertNotEqual(result["facts"]["run"]["id"], old_id,
                            "目标实例已终态后，同一创建输入应能新建实例")
        self.assertIsNone(self._pending(), "陈旧意图必须在新建时被清掉")

    def test_explicit_request_id_is_idempotent_and_bare_create_is_independent(self):
        first = self._create("req-1")
        second = self._create("req-1")
        bare = self._create()
        self.assertEqual(first["code"], "WF_OK")
        self.assertEqual(second["code"], "WF_OK")
        self.assertEqual(first["facts"]["run"]["id"], second["facts"]["run"]["id"],
                         "同一 --request-id 重试必须返回原在途实例")
        self.assertNotEqual(first["facts"]["run"]["id"], bare["facts"]["run"]["id"],
                            "裸创建即使创建输入相同也必须新建独立实例")

    def test_retry_requires_fixed_creation_input_before_publishing_record(self):
        # 当前写者先保存完整意图；停在实例记录与快照落盘之前。
        with mock.patch.object(runs, "_advance_run_create", side_effect=RuntimeError("interrupted")):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                self._create()
        intent = self._pending()
        self.assertEqual(intent["inputs"]["creation"]["inputs"], self.creation["inputs"])
        record_path = self._record_path()
        original_inputs = dict(intent["inputs"])
        intent["inputs"].pop("creation")
        session_mod.save_pending_action(str(self.root), self.intent_key, intent)
        with self.assertRaises(runs.DefinitionError) as caught:
            self._create()
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
        self.assertIn("fixed creation input", caught.exception.facts["reason"])
        self.assertFalse(record_path.exists())
        self.assertEqual(self._pending(), intent)

        intent["inputs"] = original_inputs
        session_mod.save_pending_action(str(self.root), self.intent_key, intent)
        retry = self._create()
        self.assertEqual(retry["facts"]["run"]["id"], record_path.stem)
        self.assertEqual(records.load_json(record_path)["inputs"], self.creation["inputs"])
        self.assertIsNone(self._pending())

    def test_mismatched_intent_is_still_rejected(self):
        session_mod.save_pending_action(str(self.root), self.intent_key, {
            "kind": "run.create",
            "targets": [{"kind": "definition", "id": "bounded-change"},
                        {"kind": "definition-digest", "id": "sha256:" + "b" * 64},
                        {"kind": "run", "id": "r-other"}],
            "inputs": {"inputs_digest": "sha256:" + "c" * 64},
        })
        with self.assertRaises(runs.DefinitionError) as caught:
            self._create()
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")


class TerminalReentryTest(unittest.TestCase):
    """R2：终态重入不再读旧 holder，也不再回显"写权已补释放"。"""

    def test_terminal_resume_has_no_fake_release_fact(self):
        self.assertFalse(hasattr(runs, "_resume_terminal_release"),
                         "补释放写权的实现应已删除（写权记录退役，没有写者）")
        run = {"id": "r1", "terminal": "normal",
               "action": {"id": "a1", "state": "done"}}
        result = runs._terminal_resume_result(run, "r1")
        self.assertEqual(result["code"], "WF_OK")
        self.assertNotIn("补释放", result["next"])
        self.assertNotIn("write_release", result["facts"])
        self.assertTrue(result["facts"]["resumed"])

    def test_terminal_resume_does_not_touch_the_writer_record(self):
        """签名上就没有 ctx：终态重入无法再读 holder（结构保证，不靠自觉）。

        第三个形参是**完成事实**（`runs.instance_settlement` 的投影，只读），不是上下文：
        它让"已完成"与"子记录未闭合"分开表达（0.0.78 的 H03），不引入任何 holder 读取。
        """
        import inspect

        params = list(inspect.signature(runs._terminal_resume_result).parameters)
        self.assertEqual(params, ["run", "run_id", "settlement"])
        self.assertNotIn("ctx", params)


if __name__ == "__main__":
    unittest.main()
