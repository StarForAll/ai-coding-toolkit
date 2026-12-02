"""外部提交影响核对：AI 附 diff 摘要 + 提交后通过的针对性验证即可自记（2026-12-02 人裁）。

防的失败：路径重叠本身被当成人签停点，即使 AI 能用 diff 与验证说明不影响验收/归属。
机制核的是可计算事实：全长提交号、补丁摘要、验证运行在提交之后且覆盖当前内容；
语义判断（为什么不影响）仍由 AI 给出、人只兜底证据冲突。
"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, fingerprint, records  # noqa: E402


class _Ctx:
    def __init__(self, root):
        self.root = str(root)


def _git(root, *args):
    return subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *args],
                          cwd=root, check=True, capture_output=True, text=True).stdout.strip()


class ExternalAiEvidenceTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        _git(self.root, "init", "-q")
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "a.py").write_text("base\n", encoding="utf-8")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "base")
        (self.root / "pkg" / "a.py").write_text("external\n", encoding="utf-8")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "external")
        self.commit = _git(self.root, "rev-parse", "HEAD")
        self.ctx = _Ctx(self.root)
        self.task = {
            "id": "t1", "title": "t",
            "plan": {"version": "v1", "approval": {"object_digest": "sha256:x"},
                     "verifications": [{"id": "v1", "invocation": {"kind": "argv", "argv": ["true"]},
                                        "cwd": ".", "input_refs": [], "required": True,
                                        "consume_at": "check"}]},
            "entry_snapshot": {"touch_paths": ["pkg/**"]},
            "execution": {"verification_runs": []},
        }
        self.item = {"commit": self.commit, "paths": ["pkg/a.py"]}
        self.content = check.object_content_digest(self.ctx, self.task)
        self.run = {"verification_id": "v1", "status": "passed",
                    "at": records.now_str(), "content_digest": self.content,
                    "verification_digest": fingerprint.verification_digest(
                        self.task["plan"]["verifications"][0]),
                    "head": _git(self.root, "rev-parse", "HEAD")}

    def _decision(self, source="ai:tester", **overrides):
        decision = {"choice": "已核对无影响", "source": source,
                    "subject": f"external {self.commit}", "plan_version": "v1",
                    "commit": self.commit,
                    "diff_digest": check.commit_diff_digest(self.root, self.commit),
                    "evidence_refs": ["v:v1"]}
        decision.update(overrides)
        return decision

    def _check(self, decision, run=None):
        task = dict(self.task, execution={"verification_runs": [run or self.run]})
        return check._external_checked(self.item, [decision], task, ctx=self.ctx)

    def test_ai_with_diff_and_post_commit_run_is_checked(self):
        checked, problems = self._check(self._decision())
        self.assertTrue(checked, problems)

    def test_ai_without_diff_digest_is_refused(self):
        decision = self._decision()
        decision.pop("diff_digest")
        checked, problems = self._check(decision)
        self.assertFalse(checked)
        self.assertTrue(any("diff_digest" in item for item in problems), problems)

    def test_run_before_the_commit_is_refused(self):
        run = dict(self.run, at="2020-01-01T00:00:00Z")
        checked, problems = self._check(self._decision(), run=run)
        self.assertFalse(checked)
        self.assertTrue(any("predates the commit" in item for item in problems), problems)

    def test_failed_run_is_refused(self):
        run = dict(self.run, status="failed")
        checked, _problems = self._check(self._decision(), run=run)
        self.assertFalse(checked)

    def test_run_head_not_containing_the_commit_is_refused(self):
        run = dict(self.run, head=_git(self.root, "rev-parse", "HEAD^"))
        checked, problems = self._check(self._decision(), run=run)
        self.assertFalse(checked)
        self.assertTrue(any("head does not contain the commit" in item for item in problems), problems)

    def test_subject_with_two_commits_is_refused(self):
        decision = self._decision(subject=f"external {self.commit} and {'1' * 40}")
        checked, problems = self._check(decision)
        self.assertFalse(checked)
        self.assertTrue(any("one decision per commit" in item for item in problems), problems)

    def test_run_from_another_definition_is_refused(self):
        run = dict(self.run, verification_digest="sha256:" + "0" * 64)
        checked, problems = self._check(self._decision(), run=run)
        self.assertFalse(checked)
        self.assertTrue(any("definition" in item for item in problems), problems)

    def test_run_on_other_content_is_refused(self):
        run = dict(self.run, content_digest="sha256:other")
        checked, _problems = self._check(self._decision(), run=run)
        self.assertFalse(checked)

    def test_human_decision_still_passes_without_ai_evidence(self):
        checked, _problems = self._check(self._decision(source="human:tester",
                                                       evidence_refs=[],
                                                       diff_digest=None))
        self.assertTrue(checked)


if __name__ == "__main__":
    unittest.main()
