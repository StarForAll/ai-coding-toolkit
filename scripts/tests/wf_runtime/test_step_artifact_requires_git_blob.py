"""实例产物必须登记 `git_blob`；缺身份的旧记录不再按 digest 回退核对（旧兼容清除）。"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import records, runs  # noqa: E402

RUN_ID = "run-1"
STEP_ID = "s1"
REL = f".wf/workflow-runs/{RUN_ID}/artifacts/{STEP_ID}/report.md"


class StepArtifactGitBlobRequiredTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True,
                       capture_output=True)
        path = self.root / REL
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("v1\n", encoding="utf-8")
        subprocess.run(["git", "add", REL], cwd=self.root, check=True,
                       capture_output=True)
        subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t",
                        "commit", "-qm", "artifact"], cwd=self.root, check=True,
                       capture_output=True)
        self.ctx = SimpleNamespace(root=str(self.root))
        self.digest = records.file_digest(path)
        self.run = {
            "id": RUN_ID,
            "definition": {},
            "step_results": {STEP_ID: {"outputs": [{
                "id": "out", "kind": "step_artifact", "path": REL,
                "digest": self.digest,
            }]}},
        }

    def _git(self, *args):
        return subprocess.run(["git", "-c", "core.quotePath=false", *args],
                              cwd=str(self.root), capture_output=True, text=True,
                              check=False)

    def test_missing_git_blob_blocks_all_content_identity_checks(self):
        problems = runs._content_identity_problems(
            self.ctx, self.run, RUN_ID, [REL], self._git)
        self.assertEqual([item["path"] for item in problems], [REL])
        self.assertIn("missing git_blob", problems[0]["reason"])
        self.assertTrue(runs._unprovable_content_problem(problems[0]))
        identities = runs._recorded_content_identities(
            self.ctx, self.run, RUN_ID, [REL])
        self.assertFalse(runs._content_in_head(
            self.ctx, REL, identities[REL], self._git, None))
        changes = runs._artifact_digest_changes(self.root, self.run)
        self.assertEqual(len(changes), 1)
        self.assertIn("missing git_blob", changes[0]["reason"])


if __name__ == "__main__":
    unittest.main()
