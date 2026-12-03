"""`archive --from-draft --quote` 的转录：来源/时刻/原话由入口填，摘要与路径原样保留。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import cli  # noqa: E402


class ArchiveFromDraftTest(unittest.TestCase):
    def test_transcribes_draft_with_quote(self):
        path = Path(tempfile.mkdtemp()) / "draft.json"
        path.write_text(json.dumps({"facts": {"draft": [
            {"choice": "finish", "subject": "TODO: 人读的线索", "object_digest": "",
             "reason": "TODO"},
            {"choice": "commit", "subject": ["src/a.py"], "object_digest": "",
             "reason": "TODO"},
        ]}}, ensure_ascii=False), encoding="utf-8")
        decisions = cli._decisions_from_draft(str(path), "同意归档并提交", "2026-x", source="human:test")
        self.assertEqual(len(decisions), 2)
        self.assertEqual(decisions[0]["source"], "human:test")
        self.assertEqual(decisions[0]["reason"], "同意归档并提交")
        self.assertNotIn("TODO", decisions[0]["subject"])
        self.assertEqual(decisions[1]["subject"], ["src/a.py"])
        self.assertRegex(decisions[0]["at"], r"^\d{4}-\d{2}-\d{2}T")

    def test_rejects_empty_draft(self):
        path = Path(tempfile.mkdtemp()) / "draft.json"
        path.write_text("[]", encoding="utf-8")
        with self.assertRaises(cli.CliError):
            cli._decisions_from_draft(str(path), "同意", "2026-x", source="human:test")



if __name__ == "__main__":
    unittest.main()
