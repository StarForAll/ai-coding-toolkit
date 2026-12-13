"""AI 可观察证据：路径/摘要可核时，manual 验证不必再请人复看（P2）。

主观验收仍只接受人的决定；AI 观察只接受项目内、存在且摘要匹配的 observation 证据。
"""

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, fingerprint, tasks  # noqa: E402


class AiObservationTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.artifact = self.root / "artifact.txt"
        self.artifact.write_text("observed\n", encoding="utf-8")
        self.digest = fingerprint.item(self.root, "artifact.txt")["digest"]
        self.ctx = SimpleNamespace(root=str(self.root))
        self.verification = {"id": "v1", "invocation": {"kind": "manual", "criterion": "看"},
                             "observation_allowed": True}
        self.plan = {"verifications": [self.verification]}

    def _decision(self, **overrides):
        decision = {"source": "ai:observation", "choice": "passed", "subject": "v1",
                    "plan_version": "v1",
                    "content_digest": "sha256:" + "a" * 64,
                    "observation": {"paths": ["artifact.txt"],
                                    "digests": {"artifact.txt": self.digest}}}
        decision.update(overrides)
        return decision

    def _run(self, decision):
        return check._manual_command(self.ctx, self.verification, [decision], "sha256:anchor",
                                     self.plan, "v1", content_digest="sha256:" + "a" * 64,
                                     object_ids={"v1"})

    def test_verified_observation_passes(self):
        entry = self._run(self._decision())
        self.assertEqual(entry["status"], "passed")
        self.assertIn("AI observation", entry["summary"])

    def test_missing_path_is_not_run(self):
        entry = self._run(self._decision(observation={"paths": ["missing.txt"],
                                                      "digests": {}}))
        self.assertEqual(entry["status"], "not_run")

    def test_digest_mismatch_is_not_run(self):
        entry = self._run(self._decision(observation={"paths": ["artifact.txt"],
                                                      "digests": {"artifact.txt": "sha256:0"}}))
        self.assertEqual(entry["status"], "not_run")

    def test_ai_observation_requires_declared_allowance(self):
        verification = {"id": "v1", "invocation": {"kind": "manual", "criterion": "看"}}
        entry = check._manual_command(self.ctx, verification, [self._decision()], "sha256:anchor",
                                      self.plan, "v1", content_digest="sha256:" + "a" * 64,
                                      object_ids={"v1"})
        self.assertEqual(entry["status"], "not_run")
        self.assertIn("observation_allowed", entry["summary"])

    def test_observation_paths_do_not_change_anchor_inputs(self):
        """观察证据不进入锚点：否则 --prepare 后补证据必 stale。"""
        task = {"plan": {}, "execution": {"observation_paths": ["artifact.txt"]}}
        first = check.verification_inputs_digest(self.ctx, task)
        self.artifact.write_text("changed\n", encoding="utf-8")
        second = check.verification_inputs_digest(self.ctx, task)
        self.assertEqual(first, second)

    def test_digests_are_filled_from_paths(self):
        decision = self._decision(observation={"paths": ["artifact.txt"], "digests": {}})
        tasks._fill_observation_digests(self.ctx, [decision])
        self.assertEqual(decision["observation"]["digests"]["artifact.txt"], self.digest)

    def test_human_subjective_decision_still_works(self):
        entry = self._run(self._decision(source="human:test", observation=None))
        self.assertEqual(entry["status"], "passed")


if __name__ == "__main__":
    unittest.main()
