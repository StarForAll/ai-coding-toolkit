"""停写释放的写权范围（2026-12-04 盲审 P0 回归网）。

`stop` 曾在写权空闲时对非 held 记录调 `writer.release` → `internal error`，也会释放
**其他会话**的写权（清掉对方的 handover 与代次）。判据收敛在 `release_after_stop`：
只有“本会话 held”才释放，空闲/他人持有都原样不动。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402


class StopReleaseScopeTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / ".wf").mkdir(parents=True)
        self.ctx = type("Ctx", (), {"root": str(self.root), "key": lambda self=None: "me"})()

    def tearDown(self):
        self._tmp.cleanup()

    def _write(self, record):
        (self.root / ".wf/writer.json").write_text(json.dumps(record), encoding="utf-8")

    def _read(self):
        return json.loads((self.root / ".wf/writer.json").read_text(encoding="utf-8"))

    def test_idle_writer_is_not_released(self):
        idle = {"state": "idle", "generation": 5, "holder": None}
        self._write(idle)
        out = tasks.release_after_stop(self.ctx, dict(idle))
        self.assertEqual(out.get("state"), "idle")
        self.assertEqual(self._read(), idle, "空闲记录不得被改写（旧实现在此抛内部错误）")

    def test_other_session_writer_is_not_released(self):
        other = {"state": "held", "generation": 6,
                 "holder": {"kind": "session", "id": "other", "generation": 6,
                            "scope": {"object": {"kind": "task", "id": "t1"}}},
                 "handover": {"from": "other", "receiver_session_key": "x"}}
        self._write(other)
        out = tasks.release_after_stop(self.ctx, dict(other))
        self.assertEqual(out.get("state"), "held")
        self.assertEqual(self._read(), other, "他人写权（含 handover）不得被收工清掉")

    def test_own_writer_is_released(self):
        mine = {"state": "held", "generation": 7,
                "holder": {"kind": "session", "id": "me", "generation": 7,
                           "scope": {"object": {"kind": "task", "id": "t1"}}}}
        self._write(mine)
        out = tasks.release_after_stop(self.ctx, dict(mine))
        self.assertEqual(out.get("state"), "idle")
        self.assertTrue(int(out.get("generation")) > 7)
        self.assertEqual(self._read().get("state"), "idle")


if __name__ == "__main__":
    unittest.main()
