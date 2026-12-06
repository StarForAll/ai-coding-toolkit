"""Commit readback must use the commit this process created, not HEAD."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402


class _Git:
    def __init__(self, **answers):
        self.answers = answers
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)
        key = " ".join(args)
        for prefix, value in self.answers.items():
            if key.startswith(prefix):
                if isinstance(value, Exception):
                    raise value
                return SimpleNamespace(returncode=0, stdout=value, stderr="")
        return SimpleNamespace(returncode=1, stdout="", stderr="missing")


class CommitIdentityTest(unittest.TestCase):
    def test_prefers_sha_printed_by_commit(self):
        full = "a" * 40
        git = _Git(**{
            "rev-parse --verify abc1234^{commit}": full + "\n",
            "rev-parse --verify HEAD^{commit}": "b" * 40 + "\n",
        })
        sha = tasks._commit_sha("/tmp/x", "[main abc1234] msg\n", "parent", git)
        self.assertEqual(sha, full)
        self.assertTrue(any(call[:2] == ("rev-parse", "--verify") for call in git.calls))

    def test_fallback_allows_head_only_when_parent_matches(self):
        sha = "c" * 40
        git = _Git(**{
            "rev-parse --verify HEAD^{commit}": sha + "\n",
            "rev-list --parents -n 1 " + sha: f"{sha} parent\n",
        })
        self.assertEqual(tasks._commit_sha("/tmp/x", "", "parent", git), sha)

    def test_fallback_rejects_head_from_another_commit(self):
        sha = "d" * 40
        git = _Git(**{
            "rev-parse --verify HEAD^{commit}": sha + "\n",
            "rev-list --parents -n 1 " + sha: f"{sha} other-parent\n",
        })
        with self.assertRaises(tasks.TaskError) as caught:
            tasks._commit_sha("/tmp/x", "", "parent", git)
        self.assertEqual(caught.exception.code, "WF_PERSISTENCE_FAILED")
        self.assertEqual(caught.exception.facts["reason"], "commit identity unknown")


if __name__ == "__main__":
    unittest.main()
