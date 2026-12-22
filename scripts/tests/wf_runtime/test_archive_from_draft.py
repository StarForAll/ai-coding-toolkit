"""`archive --from-draft --quote` 的转录：来源/时刻/原话由入口填，摘要与路径原样保留。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli  # noqa: E402
from wflib import tasks  # noqa: E402


class ArchiveFromDraftTest(unittest.TestCase):
    def test_rejects_draft_with_placeholder_subject(self):
        """占位句不得照抄进决定（2026-12-08 盲审 F1）：subject 里的 TODO 也要人替换。"""
        path = Path(tempfile.mkdtemp()) / "draft.json"
        path.write_text(json.dumps({"facts": {"draft": [
            {"choice": "finish", "subject": "finish t：TODO（人写：已了解结果与未核实项）",
             "object_digest": "", "reason": "TODO"}]}}, ensure_ascii=False), encoding="utf-8")
        with self.assertRaises(cli.CliError) as caught:
            cli._decisions_from_draft(str(path), "同意归档", "t", source="human:test")
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")

    def test_transcribes_draft_with_quote(self):
        """通用解析器按条目原样转录（stop/abandon 仍用 commit 条目）；归档入口在
        正式层拒绝已退役的 commit 条目，那是 tasks.cmd_archive 的判据，不在解析器。"""
        path = Path(tempfile.mkdtemp()) / "draft.json"
        path.write_text(json.dumps({"facts": {"draft": [
            {"choice": "finish", "subject": "已了解结果与未核实项：无", "object_digest": "",
             "reason": "TODO"},
            {"choice": "commit", "subject": ["src/a.py"], "object_digest": "",
             "reason": "TODO"},
        ]}}, ensure_ascii=False), encoding="utf-8")
        decisions = cli._decisions_from_draft(str(path), "同意归档并提交", "2026-x", source="human:test")
        self.assertEqual(len(decisions), 2)
        self.assertEqual(decisions[0]["source"], "human:test")
        self.assertEqual(decisions[0]["reason"], "同意归档并提交")
        self.assertEqual(decisions[0]["subject"], "已了解结果与未核实项：无")
        self.assertEqual(decisions[1]["subject"], ["src/a.py"])
        self.assertRegex(decisions[0]["at"], r"^\d{4}-\d{2}-\d{2}T")

    def test_rejects_empty_draft(self):
        path = Path(tempfile.mkdtemp()) / "draft.json"
        path.write_text("[]", encoding="utf-8")
        with self.assertRaises(cli.CliError):
            cli._decisions_from_draft(str(path), "同意", "2026-x", source="human:test")

    def test_decision_loader_leaves_content_check_to_archive(self):
        """归档入口在识别原操作后核内容绑定，通用解析器保留旧重入决定。"""
        path = Path(tempfile.mkdtemp()) / "finish.json"
        path.write_text(json.dumps([{
            "source": "human:test", "at": "2026-12-03T00:00:00Z",
            "subject": "finish t1", "choice": "finish", "reason": "结果已核对",
        }], ensure_ascii=False), encoding="utf-8")
        decisions = cli._load_decision(
            str(path), fields=("source", "at", "subject", "choice", "reason"))
        self.assertEqual(decisions[0]["choice"], "finish")


class ArchiveShownDraftTest(unittest.TestCase):
    """`archive --draft --from-draft` 走的是 tasks 侧另一条入口：草稿原样复用为决定。

    回归点：该入口曾缺 `tempfile` 导入，人在收工这一步直接拿到 `internal error:
    name 'tempfile' is not defined`（走不通、也看不出该走哪条等价路径）。
    """

    def test_reuses_shown_draft_as_decision(self):
        path = Path(tempfile.mkdtemp()) / "finish.json"
        path.write_text(json.dumps([
            {"source": "TODO human:<来源>", "at": "2026-12-08T00:00:00.000000Z",
             "subject": "finish t-1", "choice": "finish", "reason": "TODO", "object_digest": "sha256:" + "1" * 64},
            {"source": "TODO human:<来源>", "at": "2026-12-08T00:00:00.000000Z",
             "subject": ["src/a.py"], "choice": "commit", "reason": "TODO", "object_digest": ""},
        ], ensure_ascii=False), encoding="utf-8")
        captured = {}

        def fake_archive(ctx, args):
            captured["task"] = args.value("--task")
            captured["decisions"] = cli._decisions_from_draft(
                args.value("--from-draft"), args.value("--quote"), args.value("--task"),
                source=args.value("--source"))
            captured["logs"] = args.flag("--include-check-logs")
            return {"code": "WF_OK", "facts": {}}

        original = tasks.cmd_archive
        tasks.cmd_archive = fake_archive
        try:
            result = tasks._archive_with_shown_draft(
                None, "t-1", str(path), "同意收工", "human:test", include_check_logs=True)
        finally:
            tasks.cmd_archive = original

        self.assertEqual(captured["task"], "t-1")
        self.assertTrue(captured["logs"])
        self.assertEqual(len(captured["decisions"]), 2)
        first, second = captured["decisions"]
        self.assertEqual(first["source"], "human:test")
        self.assertEqual(first["reason"], "同意收工")
        self.assertEqual(first["subject"], "finish t-1")
        self.assertNotIn("TODO", json.dumps(captured["decisions"], ensure_ascii=False))
        self.assertEqual(second["subject"], ["src/a.py"])
        self.assertEqual((result or {}).get("facts", {}).get("draft_reused"), str(path))

    def test_quote_and_source_are_optional(self):
        path = Path(tempfile.mkdtemp()) / "finish.json"
        path.write_text(json.dumps([
            {"subject": "finish t-1", "choice": "finish", "reason": "TODO",
             "object_digest": "sha256:" + "1" * 64},
        ]), encoding="utf-8")
        captured = {}

        def fake_archive(ctx, args):
            captured["argv"] = {"quote": args.value("--quote"),
                                "source": args.value("--source")}
            captured["decisions"] = cli._decisions_from_draft(
                args.value("--from-draft"), args.value("--quote"),
                args.value("--task"), source=args.value("--source"))
            return {"code": "WF_OK", "facts": {}}

        original = tasks.cmd_archive
        tasks.cmd_archive = fake_archive
        try:
            tasks._archive_with_shown_draft(None, "t-1", str(path), None, None)
        finally:
            tasks.cmd_archive = original
        self.assertIsNone(captured["argv"]["quote"])
        self.assertIsNone(captured["argv"]["source"])
        self.assertEqual(captured["decisions"][0]["reason"], "按草稿确认")
        self.assertNotIn("source", captured["decisions"][0])



if __name__ == "__main__":
    unittest.main()
