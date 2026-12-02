"""2026-12-01 盲审 6 条的回归：每条一个可复现的机械判据。

覆盖：#1 普通任务的基线摘要核验、#2 轻量批准失败的草稿保留、#4 过期 spec 的事实面、
#5 验证就绪与执行同一 cwd、#6 开工期可选验证不再被当强制门禁。
（#3 是文档/指引一致性，见机制稿 §3.2 与 wf-code-review 做法 4，无产品断言。）
"""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, fingerprint, tasks  # noqa: E402

PLACEHOLDER = "{{WF_REQUIRED:convention}}"


def _ctx(root):
    return SimpleNamespace(root=str(root))


class BaselineApprovalDigestTest(unittest.TestCase):
    """#1：已批提案的摘要要按**本任务交付面**与当前内容比对（普通任务同样适用）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / ".wf").mkdir()
        (self.root / ".wf/baseline.md").write_text("approved\n", encoding="utf-8")
        (self.root / ".wf/project-config.json").write_text('{"a": 1}\n', encoding="utf-8")
        self.ctx = _ctx(self.root)
        self.approved = {
            ".wf/baseline.md": fingerprint.item(self.ctx.root, ".wf/baseline.md")["digest"],
            ".wf/project-config.json": fingerprint.item(self.ctx.root, ".wf/project-config.json")["digest"],
        }

    def tearDown(self):
        self._tmp.cleanup()

    def _task(self):
        return {"id": "T", "baseline_apply": {"files": list(self.approved), "digests": dict(self.approved)}}

    def test_delivered_baseline_changed_after_approval_is_reported(self):
        (self.root / ".wf/baseline.md").write_text("edited after approval\n", encoding="utf-8")
        changed = check.baseline_approval_problems(self.ctx, self._task(), [".wf/baseline.md"])
        self.assertEqual([item["path"] for item in changed], [".wf/baseline.md"])

    def test_other_task_change_does_not_fail_this_task(self):
        # 别处任务改了基线：本任务没有交付它，不据此判红（只核本任务交付面）。
        (self.root / ".wf/baseline.md").write_text("changed by another task\n", encoding="utf-8")
        self.assertEqual(check.baseline_approval_problems(self.ctx, self._task(), ["src/a.py"]), [])

    def test_unchanged_delivery_passes(self):
        self.assertEqual(check.baseline_approval_problems(self.ctx, self._task(), list(self.approved)), [])


class TemplateArtifactRemovalTest(unittest.TestCase):
    """#2：只删与发行模板逐字节相同的占位副本；编辑过的草稿保留。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        template_dir = self.root / ".wf/templates/task"
        template_dir.mkdir(parents=True)
        (template_dir / "design.md").write_text(f"# design\n\n{PLACEHOLDER}\n", encoding="utf-8")
        (template_dir / "implement.md").write_text(f"# implement\n\n{PLACEHOLDER}\n", encoding="utf-8")
        self.task_dir = self.root / ".wf/tasks/T-task"
        self.task_dir.mkdir(parents=True)
        self.ctx = _ctx(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_untouched_template_copies_are_removed(self):
        (self.task_dir / "design.md").write_text(f"# design\n\n{PLACEHOLDER}\n", encoding="utf-8")
        removed = tasks.remove_untouched_template_artifacts(self.ctx, str(self.task_dir))
        self.assertEqual(removed, ["design.md"])
        self.assertFalse((self.task_dir / "design.md").exists())
        self.assertFalse((self.task_dir / "implement.md").exists())

    def test_edited_draft_with_placeholder_is_kept(self):
        edited = f"# design\n\n我的方案\n\n{PLACEHOLDER}\n"
        (self.task_dir / "design.md").write_text(edited, encoding="utf-8")
        removed = tasks.remove_untouched_template_artifacts(self.ctx, str(self.task_dir))
        self.assertEqual(removed, [])
        self.assertEqual((self.task_dir / "design.md").read_text(encoding="utf-8"), edited)


class SpecStalenessTest(unittest.TestCase):
    """#4：命中未策展 → 阻断；已读但过期/extracted → 事实面（finish 人判），不再逼假签名。"""

    RULE = ".wf/spec/guides/rule.md"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        rule = self.root / self.RULE
        rule.parent.mkdir(parents=True)
        rule.write_text(
            "---\n"
            'schema_version: 1\n'
            'paths: ["src/**"]\n'
            'status: "active"\n'
            'verified_at: "extracted"\n'
            'author: "ai"\n'
            'counterexample: "绕过 src 直接写导出"\n'
            "---\n\n# 规则\n",
            encoding="utf-8")
        self.ctx = _ctx(self.root)
        self.task = {
            "id": "T",
            "plan": {"version": "sha256:" + "a" * 64, "touch_paths": ["src/**"],
                     "acceptance": [], "approval": {"object_digest": "sha256:" + "b" * 64}},
            "curation": [{"path": self.RULE, "digest": "sha256:" + "c" * 64,
                          "purpose": "已读，不适用", "released": None}],
        }

    def tearDown(self):
        self._tmp.cleanup()

    def _coverage(self, task, decisions=()):
        with patch.object(check, "object_paths", return_value=["src/a.py"]):
            return check._spec_coverage(self.ctx, task, list(decisions))

    def test_uncurated_hit_is_blocking(self):
        task = dict(self.task, curation=[])
        coverage = self._coverage(task)
        self.assertEqual(coverage["missing_curation"], [self.RULE])
        self.assertEqual(coverage["stale_curated"], [])

    def test_curated_stale_is_fact_not_blocker(self):
        coverage = self._coverage(self.task)
        self.assertEqual(coverage["missing_curation"], [])
        self.assertEqual([item["path"] for item in coverage["stale_curated"]], [self.RULE])
        self.assertEqual(coverage["unresolved"], coverage["stale_curated"])

    def test_human_pass_decision_clears_stale_item(self):
        decision = {"source": "human:lead", "at": "2026-12-01T00:00:00Z",
                    "subject": f"已读 {self.RULE} 并确认可用",
                    "object_digest": "sha256:" + "b" * 64, "choice": "passed", "reason": "核对过"}
        coverage = self._coverage(self.task, [decision])
        self.assertEqual(coverage["unresolved"], [])
        self.assertEqual(len(coverage["stale_curated"]), 1)


class VerificationCwdTest(unittest.TestCase):
    """#5：就绪检查与执行使用同一工作目录解析程序路径。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        component = self.root / "services/api"
        component.mkdir(parents=True)
        (component / "gradlew").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        self.ctx = _ctx(self.root)
        self.invocation = {"kind": "argv", "argv": ["./gradlew", "test"]}

    def tearDown(self):
        self._tmp.cleanup()

    def test_relative_program_resolves_under_approved_cwd(self):
        self.assertTrue(check._argv_ready(self.ctx.root, self.invocation, "services/api")[0])
        self.assertFalse(check._argv_ready(self.ctx.root, self.invocation, ".")[0])

    def test_resolve_uses_cwd(self):
        task = {"plan": {"verifications": [
            {"id": "v1", "consume_at": "check", "cwd": "services/api",
             "invocation": self.invocation}]}}
        self.assertEqual(check.resolve_verifications(self.ctx, task, "check"), [])
        task["plan"]["verifications"][0]["cwd"] = "."
        problems = check.resolve_verifications(self.ctx, task, "check")
        self.assertEqual([item["verification_id"] for item in problems], ["v1"])


class StartVerificationOptionalityTest(unittest.TestCase):
    """#6：开工期的可选（required=false 且未被引用）验证不再是强制门禁。"""

    MISSING = "wf-optional-start-verification-missing-binary-for-test"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.ctx = _ctx(self.root)
        self.plan = {
            "acceptance": [{"id": "a1", "verification_ids": ["must"]}],
            "verifications": [
                {"id": "opt", "consume_at": "start", "required": False,
                 "invocation": {"kind": "argv", "argv": [self.MISSING]}},
                {"id": "must", "consume_at": "start", "required": True,
                 "invocation": {"kind": "argv", "argv": [sys.executable, "-c", "print('ok')"]}},
            ],
        }
        self.task = {"id": "T", "plan": self.plan}

    def tearDown(self):
        self._tmp.cleanup()

    def test_optional_start_verification_not_in_evidence_set(self):
        self.assertEqual(tasks._start_verification_ids(self.task), ["must"])

    def test_optional_start_verification_not_executed(self):
        results = tasks._run_start_verifications(self.ctx, self.task)
        self.assertEqual([item["verification_id"] for item in results], ["must"])
        self.assertEqual(results[0]["exit_code"], 0)


if __name__ == "__main__":
    unittest.main()


class LogNameUniquenessTest(unittest.TestCase):
    """#4：清洗后同名的验证 id 不能落到同一份日志（后一次覆盖前一次）。"""

    def test_sanitized_ids_do_not_collide(self):
        self.assertNotEqual(check._safe_log_name("backend/unit"),
                            check._safe_log_name("backend-unit"))
        self.assertNotEqual(check._safe_log_name("a b"), check._safe_log_name("a/b"))

    def test_plain_ids_keep_their_name(self):
        self.assertEqual(check._safe_log_name("v1"), "v1")


class ReusedRunOnlyPassedTest(unittest.TestCase):
    """#4：只有通过运行可复用；失败运行必须现场重跑。"""

    def test_failed_run_is_not_reused(self):
        verification = {"id": "v1", "invocation": {"kind": "argv", "argv": ["true"]},
                        "cwd": ".", "required": True, "consume_at": "check"}
        digest = fingerprint.verification_digest(verification)
        run = {"verification_id": "v1", "verification_digest": digest,
               "content_digest": "sha256:c", "status": "failed", "exit_code": 1,
               "invocation": verification["invocation"], "cwd": ".", "evidence_ref": "x"}
        self.assertIsNone(check._reusable_run(verification, [run], "sha256:c"))


class ReusedLogMaterializationTest(unittest.TestCase):
    """#4：复用运行的日志要物化进本轮 check 日志目录（复杂任务审查只扫 check-logs/）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        source = self.root / "run-logs" / "x" / "v1.log"
        source.parent.mkdir(parents=True)
        source.write_text("verified output\n", encoding="utf-8")
        self.ctx = _ctx(self.root)
        self.log_dir = str(self.root / ".wf" / "tasks" / "T" / "check-logs" / "now")

    def tearDown(self):
        self._tmp.cleanup()

    def test_log_is_copied_and_digest_recorded(self):
        digest = "sha256:" + hashlib.sha256(b"verified output\n").hexdigest()
        command = {"verification_id": "v1", "evidence_ref": "run-logs/x/v1.log",
                   "log_digest": digest}
        result = check._copy_reused_log(self.ctx, command, self.log_dir)
        self.assertIsNotNone(result)
        copied = self.root / result["evidence_ref"]
        self.assertTrue(copied.is_file())
        self.assertEqual(copied.read_text(encoding="utf-8"), "verified output\n")
        self.assertTrue(result["log_digest"].startswith("sha256:"))

    def test_missing_source_log_returns_none(self):
        command = {"verification_id": "v1", "evidence_ref": "run-logs/missing.log"}
        self.assertIsNone(check._copy_reused_log(self.ctx, command, self.log_dir))
