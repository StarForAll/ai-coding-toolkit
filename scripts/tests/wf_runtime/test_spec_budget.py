"""D18 多文件预算阶梯（设计稿 §6.2）：总量超预算先减本批，余下给短提醒。"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import spec, tasks  # noqa: E402


class BatchBudgetTest(unittest.TestCase):
    def _root(self, sizes):
        root = tempfile.mkdtemp(prefix="wf-spec-budget-")
        os.makedirs(os.path.join(root, ".wf", "spec"), exist_ok=True)
        paths = []
        for index, size in enumerate(sizes):
            relative = f".wf/spec/r{index}.md"
            with open(os.path.join(root, relative), "w", encoding="utf-8") as handle:
                handle.write("# 规则 %d\n" % index + "x" * size)
            paths.append(relative)
        return root, paths

    def test_over_budget_keeps_first_batch_and_truncates_rest(self):
        root, paths = self._root([100, 100, 100])
        result = spec.batch_load_with_budget(root, paths, 250)
        self.assertTrue(result["over_budget"])
        self.assertEqual(result["loaded"], paths[:2])
        self.assertEqual(result["truncated"], [paths[2]])
        self.assertTrue(result["files"][0]["complete"])
        self.assertFalse(result["files"][2]["complete"])
        self.assertIn("规则 2", result["files"][2]["reminder"])

    def test_single_file_over_budget_is_complete(self):
        root, paths = self._root([400])
        result = spec.batch_load_with_budget(root, paths, 50)
        self.assertTrue(result["files"][0]["complete"])
        self.assertTrue(result["files"][0]["over_budget"])
        self.assertEqual(result["truncated"], [])

    def test_structure_files_are_not_rules(self):
        self.assertTrue(spec.is_structure_file(".wf/spec/index.md"))
        self.assertTrue(spec.is_structure_file(".wf/spec/pre-dev-checklist.md"))
        self.assertFalse(spec.is_structure_file(".wf/spec/guides/rule.md"))

    def test_empty_plan_without_match_is_complete(self):
        """计划触碰面无具体命中时不再要求先声明 none（2026-12-06 盲审 P2）。

        Check 会按实际交付路径复核命中（`_spec_coverage`）；这里再要一条 `--none`
        只会让另一个会话后加 spec 的在途任务多一个停点。
        """
        import tempfile
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf", "spec"), exist_ok=True)
            with open(os.path.join(root, ".wf", "spec", "rule.md"), "w", encoding="utf-8") as handle:
                handle.write("---\nschema_version: 1\nstatus: active\nauthor: human\nverified_at: 2026-01-01\npaths: [src/**]\n---\n# rule\n")
            ctx = SimpleNamespace(root=root, key=lambda required=False: "k")
            task = {"id": "t", "kind": "initialize", "curation": []}
            state = tasks.spec_read_state(ctx, task)
            self.assertTrue(state["complete"])
            self.assertEqual(state.get("deferred"), "no_plan_match")
            task["curation_declared_none"] = {"at": "2026-01-01T00:00:00Z", "purpose": "none"}
            self.assertTrue(tasks.spec_read_state(ctx, task)["complete"])

    def test_declared_none_cannot_hide_matched_rules(self):
        """机制已算出的命中不能被 --none 真空覆盖（终审 P2-4）。"""
        import tempfile
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf", "spec"), exist_ok=True)
            with open(os.path.join(root, ".wf", "spec", "rule.md"), "w", encoding="utf-8") as handle:
                handle.write('---\nschema_version: 1\nstatus: "active"\nauthor: "human"\n'
                             'verified_at: "2026-01-01"\npaths: ["src/**"]\n'
                             'counterexample: "反例"\n---\n# rule\n')
            ctx = SimpleNamespace(root=root, key=lambda required=False: "k")
            task = {"id": "t", "kind": "ordinary", "curation": [],
                    "plan": {"touch_paths": ["src/a.py"]},
                    "curation_declared_none": {"at": "2026-01-01T00:00:00Z", "purpose": "none"}}
            state = tasks.spec_read_state(ctx, task)
            # 具体路径已命中规则时，--none 不能把它藏起来：开工即要求先策展/读全
            # （r3 后续审查 b.6；宽 glob 的推迟只适用于"没有具体命中"的情形）。
            self.assertFalse(state["complete"])
            self.assertIn(".wf/spec/rule.md", state["matched"])
            self.assertIn(".wf/spec/rule.md", [item["path"] for item in state["missing"]])

    def test_concrete_match_is_required_even_with_wildcard(self):
        """宽 glob 不把已确定命中的具体路径一起推到 Check（b.6）。"""
        import tempfile
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf", "spec"), exist_ok=True)
            with open(os.path.join(root, ".wf", "spec", "api.md"), "w", encoding="utf-8") as handle:
                handle.write('---\nschema_version: 1\nstatus: "active"\nauthor: "human"\n'
                             'verified_at: "2026-01-01"\npaths: ["server/**"]\n'
                             'counterexample: "反例"\n---\n# rule\n')
            ctx = SimpleNamespace(root=root, key=lambda required=False: "k")
            task = {"id": "t", "kind": "ordinary", "curation": [],
                    "plan": {"touch_paths": ["server/api.py", "docs/**"]}}
            state = tasks.spec_read_state(ctx, task)
            self.assertTrue(state["complete"])
            self.assertIn(".wf/spec/api.md", state["uncurated"])

    def test_one_curated_rule_does_not_hide_another_concrete_match(self):
        """策展一条不等于其他具体命中可延后（b.6）。"""
        import tempfile
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, ".wf", "spec"), exist_ok=True)
            for name, pattern in (("api.md", "server/**"), ("docs.md", "docs/**")):
                with open(os.path.join(root, ".wf", "spec", name), "w", encoding="utf-8") as handle:
                    handle.write('---\nschema_version: 1\nstatus: "active"\nauthor: "human"\n'
                                 f'verified_at: "2026-01-01"\npaths: ["{pattern}"]\n'
                                 'counterexample: "反例"\ncheck: "grep -n x"\n---\n# rule\n')
            ctx = SimpleNamespace(root=root, key=lambda required=False: "k")
            api_info = spec.load_spec(root, ".wf/spec/api.md")
            task = {"id": "t", "kind": "ordinary",
                    "curation": [{"path": ".wf/spec/api.md", "released": False,
                                  "digest": api_info["digest"],
                                  "substantive_digest": spec.rule_digest(api_info["metadata"])}],
                    "plan": {"touch_paths": ["server/api.py", "docs/x.md"]}}
            state = tasks.spec_read_state(ctx, task)
            self.assertTrue(state["complete"])
            self.assertIn(".wf/spec/docs.md", state["uncurated"])

    def test_within_budget_all_complete(self):
        root, paths = self._root([20, 20])
        result = spec.batch_load_with_budget(root, paths, 500)
        self.assertEqual(result["loaded"], paths)
        self.assertFalse(result["over_budget"])


if __name__ == "__main__":
    unittest.main()
