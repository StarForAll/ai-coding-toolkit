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
import os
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

    def test_activity_without_written_paths_claims_nothing(self):
        """缺 written_paths 时不得按 changes 反推归属，也不认领共享结构文件。"""
        task = self._task(activity=[{"at": "2026-12-11T00:00:00Z", "operation": "spec.update",
                                     "changes": [{"operation": "add", "old_paths": [],
                                                  "new_paths": [".wf/spec/rules/mine.md"]}]}])
        buckets = self._buckets(task)
        self.assertIn(".wf/spec/rules/mine.md", buckets["c"])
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
                {"knowledge_activity": [{"operation": "spec.update",
                                         "written_paths": [".wf/spec/rules/mine.md"]}]}))
        self.assertFalse(state.get("unavailable"))
        self.assertEqual(violations, [])

    def test_other_governance_paths_still_require_declaration(self):
        (self.root / ".wf" / "spec" / "rules" / "other.md").write_text("别人的规则\n", encoding="utf-8")
        violations, _state = scope.declaration_violations(
            [".wf/spec/rules/other.md"], ["src/**"], str(self.root),
            fixed_duty=scope._spec_update_paths(
                {"knowledge_activity": [{"operation": "spec.update",
                                         "written_paths": [".wf/spec/rules/mine.md"]}]}))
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
                task["knowledge_activity"] = [{
                    "operation": "spec.update",
                    "written_paths": [f".wf/spec/rules/{task_id}.md"],
                    "changes": [{"operation": "add", "old_paths": [],
                                 "new_paths": [f".wf/spec/rules/{task_id}.md"]}],
                }]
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

    def test_corrupt_peer_record_is_reported_without_blocking_other_writers(self):
        """旁系损坏记录写进 unreadable 事实，其他可解析写者继续计算。"""
        directory = self.root / ".wf" / "tasks" / "t-c"
        directory.mkdir(parents=True)
        (directory / "task.json").write_text(json.dumps({
            "id": "t-c", "title": "t-c", "status": "in_progress",
            "knowledge_activity": [{"operation": "spec.update"}],
        }), encoding="utf-8")
        (self.root / ".wf" / "tasks" / "t-b" / "task.json").write_text(
            "{broken", encoding="utf-8")
        facts = tasks_mod.shared_knowledge_index(
            self.ctx, "t-a", [".wf/spec/index.md"])
        self.assertEqual(facts.get("paths"), [".wf/spec/index.md"])
        self.assertEqual([item["task"] for item in facts.get("tasks") or []], ["t-c"])
        unreadable = facts.get("unreadable") or []
        self.assertEqual(len(unreadable), 1)
        self.assertEqual(unreadable[0]["task"], "t-b")
        self.assertEqual(unreadable[0]["path"], ".wf/tasks/t-b/task.json")
        self.assertIn("invalid json", unreadable[0]["reason"])
        self.assertTrue(facts.get("uncertain"))

    def test_corrupt_only_is_not_collapsed_into_no_shared_tasks(self):
        """有损坏记录但没有可解析写者时，不得返回 {}（不能折成“没有共享任务”）。"""
        (self.root / ".wf" / "tasks" / "t-b" / "task.json").write_text(
            "{broken", encoding="utf-8")
        facts = tasks_mod.shared_knowledge_index(
            self.ctx, "t-a", [".wf/spec/index.md"])
        self.assertNotEqual(facts, {})
        self.assertEqual(facts.get("paths"), [".wf/spec/index.md"])
        self.assertEqual(facts.get("tasks"), [])
        self.assertTrue(facts.get("unreadable"))
        self.assertTrue(facts.get("uncertain"))

    def test_corrupt_peer_does_not_affect_task_without_shared_index(self):
        """当前任务不提交共享结构文件时不读取旁系记录，也不产生共享索引事实。"""
        (self.root / ".wf" / "tasks" / "t-b" / "task.json").write_text(
            "{broken", encoding="utf-8")
        self.assertEqual(tasks_mod.shared_knowledge_index(
            self.ctx, "t-a", [".wf/spec/rules/t-a.md"]), {})


class SharedStructureMissingReferencesTest(unittest.TestCase):
    """共享索引/checklist 新增指针引用的规则文件必须随本次提交或已在 HEAD 入库。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        _git(self.root, "init", "-q")
        _git(self.root, "config", "user.email", "tests@example.com")
        _git(self.root, "config", "user.name", "tests")
        os.makedirs(self.root / ".wf" / "spec" / "rules", exist_ok=True)
        (self.root / ".wf" / "spec" / "index.md").write_text(
            "# spec 索引\n\n## 规则\n", encoding="utf-8")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "init")
        self.ctx = SimpleNamespace(root=str(self.root))

    def _add_pointer(self, rule=".wf/spec/rules/a.md"):
        (self.root / rule).write_text("# rule\n", encoding="utf-8")
        with open(self.root / ".wf" / "spec" / "index.md", "a", encoding="utf-8") as handle:
            handle.write(f"- [a.md]({rule})\n")

    def test_new_pointer_without_rule_in_commit_or_head_is_missing(self):
        self._add_pointer()
        problems = tasks_mod.shared_structure_missing_references(
            self.ctx, [".wf/spec/index.md"])
        self.assertEqual(problems, [{
            "structure": ".wf/spec/index.md",
            "referenced": ".wf/spec/rules/a.md",
            "reason": "referenced file is not in this commit or HEAD",
            "owner_task": None,
        }])

    def test_new_pointer_with_rule_in_commit_is_clean(self):
        self._add_pointer()
        self.assertEqual(tasks_mod.shared_structure_missing_references(
            self.ctx, [".wf/spec/index.md", ".wf/spec/rules/a.md"]), [])

    def test_pointer_to_file_already_in_head_is_clean(self):
        (self.root / ".wf" / "spec" / "rules" / "a.md").write_text("# rule\n", encoding="utf-8")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "add rule")
        with open(self.root / ".wf" / "spec" / "index.md", "a", encoding="utf-8") as handle:
            handle.write("- [a.md](.wf/spec/rules/a.md)\n")
        self.assertEqual(tasks_mod.shared_structure_missing_references(
            self.ctx, [".wf/spec/index.md"]), [])

    def test_missing_reference_reports_owner_task(self):
        self._add_pointer()
        directory = self.root / ".wf" / "tasks" / "t-b"
        directory.mkdir(parents=True)
        (directory / "task.json").write_text(json.dumps({
            "id": "t-b", "status": "in_progress",
            "knowledge_activity": [{"operation": "spec.update",
                                    "written_paths": [".wf/spec/rules/a.md"]}],
        }), encoding="utf-8")
        problems = tasks_mod.shared_structure_missing_references(
            self.ctx, [".wf/spec/index.md"], "t-a")
        self.assertEqual(problems[0]["owner_task"], "t-b")

    def _commit_linked_rule(self):
        (self.root / ".wf" / "spec" / "rules" / "a.md").write_text("# rule\n", encoding="utf-8")
        with open(self.root / ".wf" / "spec" / "index.md", "a", encoding="utf-8") as handle:
            handle.write("- [a.md](.wf/spec/rules/a.md)\n")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "link rule")

    def test_deleted_rule_without_index_update_is_dangling(self):
        self._commit_linked_rule()
        (self.root / ".wf" / "spec" / "rules" / "a.md").unlink()
        problems = tasks_mod.shared_structure_missing_references(
            self.ctx, [".wf/spec/rules/a.md"])
        self.assertTrue(any(
            item["structure"] == ".wf/spec/index.md"
            and item["referenced"] == ".wf/spec/rules/a.md"
            and "deleted" in item["reason"]
            for item in problems), problems)

    def test_deleted_rule_with_index_update_is_clean(self):
        self._commit_linked_rule()
        (self.root / ".wf" / "spec" / "rules" / "a.md").unlink()
        index = self.root / ".wf" / "spec" / "index.md"
        index.write_text("\n".join(line for line in index.read_text(encoding="utf-8").splitlines()
                                   if "rules/a.md" not in line) + "\n", encoding="utf-8")
        self.assertEqual(tasks_mod.shared_structure_missing_references(
            self.ctx, [".wf/spec/rules/a.md", ".wf/spec/index.md"]), [])

    def test_unrelated_old_dangling_link_is_not_blocked(self):
        index = self.root / ".wf" / "spec" / "index.md"
        with open(index, "a", encoding="utf-8") as handle:
            handle.write("- [old.md](.wf/spec/rules/old.md)\n")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", "old dangling")
        self.assertEqual(tasks_mod.shared_structure_missing_references(
            self.ctx, [".wf/spec/index.md"]), [])
