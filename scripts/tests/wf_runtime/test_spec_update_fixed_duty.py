"""R8：spec-update 的知识面是**固定职责**（2026-12-11）。

"这次学到了什么"没法在 Plan 期预告，因此把 `.wf/spec/**`、`.wf/out-of-scope/**` 写进
`touch_paths` 不该是前置条件：范围由知识通道自己的校验承担（可写类别、边界、引用冲突、
结构/元数据），事后面对人是提交签名与 Check 的规则版本锚点。本文件锁三件事：

- 逐路径范围判定：知识面放行，其余目标仍要求批准触碰面 / `expand`；
- 归类：本任务**实际写过**的知识面路径按交付归类（`knowledge_activity` 是唯一来源），
  别人的知识改动不被认领；
- 只归本次实际改写过的结构文件（索引/两份 checklist），不因有知识活动就认领全部。
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import paths as paths_mod, scope  # noqa: E402
from wflib import tasks as tasks_mod  # noqa: E402


def _git(root, *args):
    return subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=str(root),
                          capture_output=True, text=True, check=False)


class KnowledgeTargetClassTest(unittest.TestCase):
    def test_knowledge_prefixes_are_fixed_duty(self):
        self.assertTrue(paths_mod.knowledge_target_allowed(".wf/spec/rules/x.md"))
        self.assertTrue(paths_mod.knowledge_target_allowed(".wf/out-of-scope/foo.md"))
        self.assertFalse(paths_mod.knowledge_target_allowed(".wf/baseline.md"))
        self.assertFalse(paths_mod.knowledge_target_allowed("src/x.py"))

    def test_write_class_keeps_baseline_and_config(self):
        # baseline-apply 的通道不变：基线/配置仍在可写类别里
        self.assertTrue(paths_mod.write_target_allowed(".wf/baseline.md"))
        self.assertTrue(paths_mod.write_target_allowed(".wf/project-config.json"))
        self.assertTrue(paths_mod.write_target_allowed(".wf/spec/rules/x.md"))


class SpecUpdateScopeProblemTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.ctx = SimpleNamespace(root=str(self.root))
        directory = self.root / ".wf" / "tasks" / "t1"
        directory.mkdir(parents=True)
        # `task_dir` 按记录解析：没有 task.json 时连 expand 授权都找不到
        (directory / "task.json").write_text(json.dumps({"id": "t1", "title": "t"}), encoding="utf-8")

    def test_knowledge_target_needs_no_touch_path(self):
        self.assertIsNone(tasks_mod._spec_update_scope_problem(
            self.ctx, "t1", ["src/**"], ".wf/spec/rules/x.md"))

    def test_other_target_still_needs_coverage(self):
        problem = tasks_mod._spec_update_scope_problem(
            self.ctx, "t1", ["src/**"], ".wf/baseline.md")
        self.assertEqual(problem["reason"],
                         "spec target not covered by approved touch_paths or expand authorization")
        self.assertEqual(problem["path"], ".wf/baseline.md")
        self.assertTrue(any("spec-update" in exit_ for exit_ in problem["exits"]))

    def test_other_target_covered_by_touch_or_expand(self):
        self.assertIsNone(tasks_mod._spec_update_scope_problem(
            self.ctx, "t1", [".wf/baseline.md"], ".wf/baseline.md"))

    def test_expand_authorization_still_works(self):
        from wflib import authorize

        # 声明路径必须真实存在（"确认了一片不存在的区域"不算覆盖）
        (self.root / ".wf" / "project-config.json").write_text("{}\n", encoding="utf-8")
        authorize.record_authorization(str(self.root / ".wf" / "tasks" / "t1"), "expand",
                                      {"choice": "expand", "paths": [".wf/project-config.json"],
                                       "quote": "同意改配置", "by": "human:t",
                                       "at": "2026-12-11T00:00:00Z",
                                       "source": "user-declared"}, root=str(self.root))
        self.assertIsNone(tasks_mod._spec_update_scope_problem(
            self.ctx, "t1", ["src/**"], ".wf/project-config.json"))


class KnowledgeOwnershipTest(unittest.TestCase):
    """本任务写过的知识面路径按交付归类；别人的、以及从未写过的仍是外来/面外。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        _git(self.root, "init", "-q")
        _git(self.root, "config", "user.email", "tests@example.com")
        _git(self.root, "config", "user.name", "tests")
        (self.root / "src").mkdir()
        (self.root / "src" / "a.py").write_text("v1\n", encoding="utf-8")
        (self.root / ".wf" / "spec" / "rules").mkdir(parents=True)
        (self.root / ".wf" / "spec" / "index.md").write_text("# index\n", encoding="utf-8")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "init")
        # 本任务写的新规则 + 另一个任务写的规则 + 索引同步改动（都未提交）
        (self.root / ".wf" / "spec" / "rules" / "mine.md").write_text(
            "---\nconcept: mine\nstatus: active\n---\n正文\n", encoding="utf-8")
        (self.root / ".wf" / "spec" / "rules" / "other.md").write_text(
            "---\nconcept: other\nstatus: active\n---\n正文\n", encoding="utf-8")
        (self.root / ".wf" / "spec" / "index.md").write_text("# index\n- mine\n", encoding="utf-8")

    def _task(self, *, activity):
        task = {"id": "t1", "title": "t", "status": "in_progress", "phase": "execute",
                "plan": {"version": "v1", "complexity": "light", "touch_paths": ["src/**"]},
                "entry_snapshot": {"touch_paths": ["src/**"]},
                "execution": {"required_steps": [], "actions": [],
                              "human_decisions": [], "debug_declarations": []}}
        if activity is not None:
            task["knowledge_activity"] = activity
        return task

    def _buckets(self, task):
        classified = scope.classify_candidates(self.root, task)
        buckets = classified["buckets"]
        return {name: list(buckets[name]) for name in ("c", "e", "f")}

    def test_own_knowledge_paths_are_delivery(self):
        task = self._task(activity=[{"at": "2026-12-11T00:00:00Z", "operation": "spec.update",
                                     "changes": [{"operation": "add", "old_paths": [],
                                                  "new_paths": [".wf/spec/rules/mine.md"]}],
                                     "written_paths": [".wf/spec/rules/mine.md",
                                                       ".wf/spec/index.md"]}])
        buckets = self._buckets(task)
        self.assertIn(".wf/spec/rules/mine.md", buckets["e"])
        # 本次实际同步过的结构文件归本任务
        self.assertIn(".wf/spec/index.md", buckets["e"])
        # 没写过的知识路径不认领（另一个会话的在改文件仍在 c，不抢）
        self.assertIn(".wf/spec/rules/other.md", buckets["c"])
        self.assertNotIn(".wf/spec/rules/other.md", buckets["e"])

    def test_activity_that_did_not_sync_structure_does_not_claim_it(self):
        task = self._task(activity=[{"at": "2026-12-11T00:00:00Z", "operation": "spec.update",
                                     "changes": [{"operation": "update", "old_paths": [],
                                                  "new_paths": [".wf/spec/rules/mine.md"]}],
                                     "written_paths": [".wf/spec/rules/mine.md"]}])
        buckets = self._buckets(task)
        self.assertIn(".wf/spec/rules/mine.md", buckets["e"])
        # 只更新已登记规则正文：共享结构文件未改写，不能随历史活动被认领
        self.assertIn(".wf/spec/index.md", buckets["c"])
        self.assertNotIn(".wf/spec/index.md", buckets["e"])

    def test_without_activity_knowledge_paths_are_foreign(self):
        buckets = self._buckets(self._task(activity=None))
        self.assertIn(".wf/spec/rules/mine.md", buckets["c"])
        self.assertNotIn(".wf/spec/rules/mine.md", buckets["e"])

    def test_legacy_activity_without_written_paths_claims_only_change_paths(self):
        """旧记录缺 written_paths 时只按 changes 归属，不凭空认领共享结构文件。"""
        task = self._task(activity=[{"at": "2026-12-11T00:00:00Z", "operation": "spec.update",
                                     "changes": [{"operation": "add", "old_paths": [],
                                                  "new_paths": [".wf/spec/rules/mine.md"]}]}])
        buckets = self._buckets(task)
        self.assertIn(".wf/spec/rules/mine.md", buckets["e"])
        self.assertIn(".wf/spec/index.md", buckets["c"])

    def test_activity_without_paths_claims_nothing(self):
        """旧记录（只有计数/摘要、没有 paths）不认领规则文件或结构文件。"""
        task = self._task(activity=[{"at": "2026-12-11T00:00:00Z", "operation": "spec.update",
                                     "changes": []}])
        buckets = self._buckets(task)
        self.assertIn(".wf/spec/index.md", buckets["c"])      # 无 paths ⇒ 不认领
        self.assertIn(".wf/spec/rules/mine.md", buckets["c"])


if __name__ == "__main__":
    unittest.main()


class DeclarationExemptionTest(unittest.TestCase):
    """R8 与治理面声明门禁的一致性：固定职责的知识写入不构成"未声明的治理面改动"。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / ".wf").mkdir()
        (self.root / ".wf" / "baseline.md").write_text(
            "# 基线\n\n<!-- wf-governance:v1 -->\n```json\n"
            '{"paths": [".wf/spec/**"], "reason": "spec 决定验收口径", '
            '"decided_by": "human:t", "decided_at": "2026-12-11T00:00:00Z"}\n'
            "```\n", encoding="utf-8")
        (self.root / ".wf" / "spec" / "rules").mkdir(parents=True)
        (self.root / ".wf" / "spec" / "rules" / "mine.md").write_text("规则\n", encoding="utf-8")

    def test_knowledge_path_would_violate_without_fixed_duty(self):
        violations, state = scope.declaration_violations(
            [".wf/spec/rules/mine.md"], ["src/**"], str(self.root))
        self.assertFalse(state.get("unavailable"))
        self.assertEqual([item["path"] for item in violations], [".wf/spec/rules/mine.md"])

    def test_fixed_duty_knowledge_path_is_not_a_violation(self):
        violations, state = scope.declaration_violations(
            [".wf/spec/rules/mine.md"], ["src/**"], str(self.root),
            fixed_duty=scope._spec_update_paths(
                {"knowledge_activity": [{"operation": "spec.update", "changes": [
                    {"operation": "add", "old_paths": [], "new_paths": [".wf/spec/rules/mine.md"]}]}]}))
        self.assertFalse(state.get("unavailable"))
        self.assertEqual(violations, [])

    def test_other_governance_paths_still_require_declaration(self):
        (self.root / ".wf" / "spec" / "rules" / "other.md").write_text("别人的规则\n", encoding="utf-8")
        violations, _state = scope.declaration_violations(
            [".wf/spec/rules/other.md"], ["src/**"], str(self.root),
            fixed_duty=scope._spec_update_paths(
                {"knowledge_activity": [{"operation": "spec.update", "changes": [
                    {"operation": "add", "old_paths": [], "new_paths": [".wf/spec/rules/mine.md"]}]}]}))
        self.assertEqual([item["path"] for item in violations], [".wf/spec/rules/other.md"])


class SharedKnowledgeIndexTest(unittest.TestCase):
    """b3：共享索引是整文件提交——并行写者必须作为事实出现在归档草稿里。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        ctx = SimpleNamespace(root=str(self.root))

        def _task(task_id, spec_activity):
            directory = self.root / ".wf" / "tasks" / task_id
            directory.mkdir(parents=True)
            task = {"id": task_id, "title": task_id, "status": "in_progress"}
            if spec_activity:
                task["knowledge_activity"] = [{"operation": "spec.update", "changes": [
                    {"operation": "add", "old_paths": [], "new_paths": [f".wf/spec/rules/{task_id}.md"]}]}]
            (directory / "task.json").write_text(json.dumps(task), encoding="utf-8")

        _task("t-a", True)
        _task("t-b", True)
        self.ctx = ctx

    def test_parallel_knowledge_writer_is_reported(self):
        facts = tasks_mod.shared_knowledge_index(
            self.ctx, "t-a", [".wf/spec/index.md", ".wf/spec/rules/t-a.md"])
        self.assertEqual(facts.get("paths"), [".wf/spec/index.md"])
        self.assertEqual([item["task"] for item in facts.get("tasks") or []], ["t-b"])

    def test_no_other_writer_or_no_structure_file_reports_nothing(self):
        self.assertEqual(tasks_mod.shared_knowledge_index(
            self.ctx, "t-a", [".wf/spec/rules/t-a.md"]), {})
        (self.root / ".wf" / "tasks" / "t-b" / "task.json").write_text(
            json.dumps({"id": "t-b", "title": "t-b", "status": "in_progress"}), encoding="utf-8")
        self.assertEqual(tasks_mod.shared_knowledge_index(
            self.ctx, "t-a", [".wf/spec/index.md"]), {})
