"""定稿失败不能消费掉已准备的结果（2026-12-10）。

逐项人工验收：--prepare 跑完自动验证，先交第一项、第二项未答 → 定稿失败；
此时自动验证的结果仍有效，清掉 check_prepared 会逼人把长测再跑一遍。
只有**通过**的定稿才消费准备结果。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check as check_mod  # noqa: E402
from wflib import records, tasks  # noqa: E402

ANCHOR = "sha256:" + "a" * 64


class _NullLock:
    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class Args:
    def __init__(self, argv):
        self.argv = argv

    def value(self, name):
        if name in self.argv:
            index = self.argv.index(name)
            return self.argv[index + 1] if index + 1 < len(self.argv) else None
        return None

    def flag(self, name):
        return name in self.argv


def _state():
    return {"anchor": ANCHOR, "plan": {"verifications": []}, "decisions": [],
            "parts": {"content_digest": "sha256:" + "b" * 64,
                      "verification_inputs_digest": "sha256:" + "c" * 64},
            "internal_review": None, "exclusion_records": [], "curation_records": [],
            "step_contract": None, "covered_ids": [], "started": "2026-12-10T00:00:00Z"}


class PreparedRetentionTest(unittest.TestCase):
    def test_failed_finalize_keeps_check_prepared(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        task = {"id": "t1", "title": "t", "status": "in_progress", "phase": "check",
                "plan": {"complexity": "light", "verifications": []},
                "execution": {"check_prepared": {"anchor": ANCHOR,
                                                 "content_digest": "sha256:" + "b" * 64,
                                                 "inputs_digest": "sha256:" + "c" * 64,
                                                 "commands": []}},
                "reviews": {}, "check_history": []}
        (root / "task.json").write_text(json.dumps(task), encoding="utf-8")
        saved = {}

        def _finish(_ctx, path, current, *_a, **_k):
            saved["task"] = dict(current)
            return current

        ctx = type("Ctx", (), {"root": str(root),
                               "debug_threshold": staticmethod(lambda: 3),
                               "rule_version": staticmethod(lambda: "sha256:" + "d" * 64)})()
        with mock.patch.object(check_mod, "run_check_scope", return_value=_state()), \
                mock.patch.object(check_mod, "run_check_execute", return_value=[]), \
                mock.patch.object(tasks, "_prepared_check_matches", return_value=True), \
                mock.patch.object(check_mod, "current_anchor", return_value=(ANCHOR, {})), \
                mock.patch.object(check_mod, "run_check_finish",
                                  return_value=({"id": "c1", "result": "fail",
                                                 "anchor": {"check_anchor": ANCHOR}},
                                                "WF_CHECK_FAILED", {})), \
                mock.patch("wflib.lock.acquire", return_value=_NullLock()), \
                mock.patch.object(tasks, "require_held_for", return_value=({}, {})), \
                mock.patch.object(tasks, "_plan_is_light", return_value=True), \
                mock.patch.object(tasks, "write_scope"), \
                mock.patch.object(tasks, "_require_task_dir", return_value=str(root)), \
                mock.patch.object(tasks, "_apply_debug_inputs"), \
                mock.patch.object(tasks, "apply_curation_records"), \
                mock.patch.object(tasks, "_start_task_action",
                                  return_value=(task, {"id": "a1", "state": "applied"})), \
                mock.patch.object(tasks, "_finish_task_action", _finish), \
                mock.patch("wflib.gates.write_receipt"), \
                mock.patch("wflib.gates.compute_P", return_value={}), \
                mock.patch("wflib.gates.evaluate", return_value=[]):
            with self.assertRaises(tasks.TaskError) as caught:
                tasks.cmd_task_check(ctx, Args(["--task", "t1", "--finalize"]))
        self.assertEqual(caught.exception.code, "WF_CHECK_FAILED")
        self.assertIn("check_prepared", saved.get("task", {}).get("execution", {}),
                      "定稿失败后准备结果被消费掉了")


if __name__ == "__main__":
    unittest.main()
