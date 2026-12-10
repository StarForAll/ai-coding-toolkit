"""Two independent processes serialize record writes through the project lock."""

import json
import multiprocessing
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import lock, records  # noqa: E402


def _worker(root: str, rounds: int) -> None:
    path = Path(root) / ".wf" / "counter.json"
    for _ in range(rounds):
        with lock.acquire(root, holder_hint="parallel-test"):
            current = records.load_json(str(path), {}) or {}
            value = int(current.get("value") or 0)
            records.write_json(str(path), {"value": value + 1})


class TwoProcessRecordLockTest(unittest.TestCase):
    def test_two_processes_do_not_lose_updates(self):
        with tempfile.TemporaryDirectory() as root:
            (Path(root) / ".wf").mkdir(parents=True)
            ctx = multiprocessing.get_context("fork")
            procs = [ctx.Process(target=_worker, args=(root, 20)) for _ in range(2)]
            for proc in procs:
                proc.start()
            for proc in procs:
                proc.join(30)
                self.assertEqual(proc.exitcode, 0)
            data = json.loads((Path(root) / ".wf" / "counter.json").read_text(encoding="utf-8"))
            self.assertEqual(data["value"], 40)


if __name__ == "__main__":
    unittest.main()