"""任务级去向只认预览对象：裸数组、缺身份、空 preview_digest 一律拒绝；空映射合法。"""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402


class DispositionShapeTest(unittest.TestCase):
    def _rejects(self, payload):
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._normalize_abandon_disposition(None, "t1", payload)
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
        return caught.exception

    def test_bare_array_is_rejected(self):
        self._rejects([{"object": "src/a.py", "action": "commit", "reason": "x"}])

    def test_missing_identity_fields_are_rejected(self):
        self._rejects({"changes": [{"object": "src/a.py", "action": "commit"}]})
        self._rejects({"contents": {}, "changes": []})

    def test_empty_or_null_preview_digest_is_rejected(self):
        self._rejects({"preview_digest": None, "contents": {}, "changes": []})
        self._rejects({"preview_digest": "", "contents": {}, "changes": []})
        self._rejects({"preview_digest": "   ", "contents": {}, "changes": []})

    def test_valid_empty_mapping_is_accepted(self):
        digest = tasks.preview_contents_digest("task.abandon", "t1", {})
        payload = {"preview_digest": digest, "contents": {}, "changes": []}
        normalized, changes = tasks._normalize_abandon_disposition(None, "t1", payload)
        self.assertEqual(normalized["contents"], {})
        self.assertEqual(changes, [])

    def test_valid_preview_object_keeps_identity(self):
        draft = tasks.preview_delivery_draft(
            "task.abandon", "t1", {"src/a.py": "100644:" + "a" * 40})
        draft["changes"][0].update({"action": "commit", "reason": "提交"})
        normalized, changes = tasks._normalize_abandon_disposition(None, "t1", draft)
        self.assertEqual(normalized["contents"], {"src/a.py": "100644:" + "a" * 40})
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["action"], "commit")


if __name__ == "__main__":
    unittest.main()
