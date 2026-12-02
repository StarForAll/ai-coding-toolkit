"""外部提交影响核对：AI 附 diff 摘要 + 提交后通过的针对性验证即可自记（2026-12-02 人裁）。

防的失败：路径重叠本身被当成人签停点，即使 AI 能用 diff 与验证说明不影响验收/归属。
机制核的是可计算事实：全长提交号、补丁摘要、验证运行在提交之后且覆盖当前内容；
语义判断（为什么不影响）仍由 AI 给出、人只兜底证据冲突。
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, config, fingerprint, records  # noqa: E402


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
        # 锚点输入齐备（锚点算得出，才能验证「旧锚点证据被拒」这条）：
        # 缺基线/配置时 `_current_anchor_value` 返回 None，本用例会退化成"不收紧"。
        (self.root / ".wf").mkdir(exist_ok=True)
        (self.root / ".wf" / "baseline.md").write_text("# 基线\n", encoding="utf-8")
        (self.root / ".wf" / "project-config.json").write_text(
            json.dumps(config.skeleton()), encoding="utf-8")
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
                     "acceptance": [{"id": "a1", "statement": "s",
                                     "verification_ids": ["v1"]}],
                     "acceptance_digest": "sha256:" + "a" * 64,
                     "verifications": [{"id": "v1", "invocation": {"kind": "argv", "argv": ["true"]},
                                        "cwd": ".", "input_refs": [], "required": True,
                                        "consume_at": "check"}]},
            "entry_snapshot": {"touch_paths": ["pkg/**"]},
            "execution": {"verification_runs": []},
        }
        self.item = {"commit": self.commit, "paths": ["pkg/a.py"]}
        self.content = check.object_content_digest(self.ctx, self.task)
        self.anchor = check._current_anchor_value(self.ctx, self.task)
        self.run = {"verification_id": "v1", "status": "passed",
                    "at": records.now_str(), "content_digest": self.content,
                    "verification_digest": fingerprint.verification_digest(
                        self.task["plan"]["verifications"][0]),
                    "check_anchor": self.anchor,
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

    def _check_runs(self, decision, runs):
        task = dict(self.task, execution={"verification_runs": runs})
        return check._external_checked(self.item, [decision], task, ctx=self.ctx)

    def test_ai_with_diff_and_post_commit_run_is_checked(self):
        checked, problems = self._check(self._decision())
        self.assertTrue(checked, problems)

    def test_later_failure_invalidates_earlier_pass_on_same_content(self):
        failed = dict(self.run, status="failed", at="2099-01-01T00:00:00Z")
        checked, problems = self._check_runs(self._decision(), [self.run, failed])
        self.assertFalse(checked)
        self.assertTrue(any("latest matching run is failed" in item for item in problems), problems)

    def test_new_pass_after_failure_is_accepted(self):
        failed = dict(self.run, status="failed", at="2026-01-01T00:00:00Z")
        passed = dict(self.run, at="2099-01-01T00:00:00Z")
        checked, problems = self._check_runs(self._decision(), [self.run, failed, passed])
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

    def test_run_under_a_stale_check_anchor_is_refused(self):
        """规则输入（config/spec）变了：旧锚点下的通过证明的是另一套规则（a.5）。"""
        run = dict(self.run, check_anchor="sha256:" + "0" * 64)
        checked, problems = self._check_runs(self._decision(), [run])
        self.assertFalse(checked)
        self.assertTrue(any("different check anchor" in item for item in problems), problems)

    def test_draft_candidates_agree_with_the_decision(self):
        """同一验证先通过后失败：草稿不再推荐旧通过，正式判定也拒绝它。"""
        failed = dict(self.run, status="failed", at="2099-01-01T00:00:00Z")
        task = dict(self.task, execution={"verification_runs": [self.run, failed]})
        self.assertEqual(check.post_commit_runs(self.ctx, task, self.commit), [])
        checked, _problems = check._external_checked(
            self.item, [self._decision()], task, ctx=self.ctx)
        self.assertFalse(checked)

    def test_draft_candidate_is_the_latest_passing_run(self):
        passed = dict(self.run, at="2099-01-01T00:00:00Z")
        task = dict(self.task, execution={"verification_runs": [self.run, passed]})
        candidates = check.post_commit_runs(self.ctx, task, self.commit)
        self.assertEqual([item.get("at") for item in candidates], [passed["at"]])

    def test_human_decision_still_passes_without_ai_evidence(self):
        checked, _problems = self._check(self._decision(source="human:tester",
                                                       evidence_refs=[],
                                                       diff_digest=None))
        self.assertTrue(checked)


if __name__ == "__main__":
    unittest.main()
