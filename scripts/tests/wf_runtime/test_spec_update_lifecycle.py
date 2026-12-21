"""本轮操作生命周期修正的机制回归：起草依据/执行前像、可续做计划与跨入口事实。"""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
PAYLOAD = REPO / "docs" / "workflows" / "wf" / "payload"
sys.path.insert(0, str(PAYLOAD / "lib"))

from wflib import records, scope, spec as spec_mod, tasks  # noqa: E402


def _rule(body="old"):
    return ('---\n'
            'schema_version: 1\n'
            'paths: ["src/calc.py"]\n'
            'status: "active"\n'
            'verified_at: "2026-12-13"\n'
            'author: "human"\n'
            'counterexample: "x"\n'
            'check: "true"\n'
            '---\n\n'
            f'# {body}\n')


def _project():
    root = tempfile.mkdtemp(prefix="wf-spec-life-")
    os.makedirs(os.path.join(root, ".wf", "spec", "rules"), exist_ok=True)
    rule_rel = ".wf/spec/rules/calc.md"
    with open(os.path.join(root, rule_rel), "w", encoding="utf-8") as handle:
        handle.write(_rule())
    for name in ("index.md", "pre-dev-checklist.md", "quality-checklist.md"):
        with open(os.path.join(root, ".wf", "spec", name), "w", encoding="utf-8") as handle:
            handle.write("# spec\n\n- [calc.md](.wf/spec/rules/calc.md)\n")
    return root, rule_rel


class SpecUpdateLifecycleTest(unittest.TestCase):
    def test_draft_basis_and_mechanism_before_image_are_distinct(self):
        root, rule_rel = _project()
        old_digest = records.file_digest(os.path.join(root, rule_rel))
        change = {"operation": "update", "new_paths": [rule_rel],
                  "content": _rule("mine"), "before_digests": [old_digest]}
        self.assertTrue(spec_mod.validate_changes(root, [change], resume=False))
        with open(os.path.join(root, rule_rel), "w", encoding="utf-8") as handle:
            handle.write(_rule("other task"))
        other_digest = records.file_digest(os.path.join(root, rule_rel))
        before_images = spec_mod.capture_before_images(root, [change])
        self.assertEqual(before_images[0]["targets"][0]["digest"], other_digest)
        self.assertNotEqual(before_images[0]["targets"][0]["digest"], old_digest)
        with self.assertRaises(spec_mod.SpecError) as caught:
            spec_mod.validate_changes(root, [change], resume=False,
                                      before_images=before_images)
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
        self.assertIn("draft basis mismatch", caught.exception.facts["reason"])
        with open(os.path.join(root, rule_rel), "r", encoding="utf-8") as handle:
            self.assertIn("# other task", handle.read())

    def test_partial_plan_skips_after_state_and_rejects_unknown_state(self):
        root, rule_rel = _project()
        before = records.file_digest(os.path.join(root, rule_rel))
        change = {"operation": "disable", "old_paths": [rule_rel], "new_paths": [],
                  "before_digests": [before], "reference_dispositions": []}
        before_images = spec_mod.capture_before_images(root, [change])
        spec_mod.validate_changes(root, [change], resume=False,
                                  before_images=before_images)
        plan = spec_mod.build_change_plan(root, [change], before_images)
        # 模拟规则正文已改、索引同步尚未发生的部分失败现场。
        first_step = plan["steps"][0]
        self.assertEqual(spec_mod._apply_planned_step(root, first_step, change=change),
                         "apply")
        index_path = os.path.join(root, ".wf/spec/index.md")
        original_index = Path(index_path).read_text(encoding="utf-8")
        Path(index_path).write_text(
            original_index + f"- [unknown]({rule_rel})\n", encoding="utf-8")
        with self.assertRaises(spec_mod.SpecError) as caught:
            spec_mod.apply_change_plan(root, [change], plan)
        self.assertEqual(caught.exception.code, "WF_SEMANTIC_DECISION")
        self.assertIn("cannot merge remove",
                      caught.exception.facts["reason"])
        # 恢复为计划前状态后重入：已完成的第一步按预期后像跳过，后置同步补齐。
        Path(index_path).write_text(original_index, encoding="utf-8")
        applied = spec_mod.apply_change_plan(root, [change], plan)
        self.assertEqual(applied[0]["operation"], "disable")
        with open(os.path.join(root, rule_rel), "r", encoding="utf-8") as handle:
            self.assertIn('status: "disabled"', handle.read())
        with open(index_path, "r", encoding="utf-8") as handle:
            self.assertNotIn(rule_rel, handle.read())

    def test_pending_spec_blocks_knowledge_default_and_owns_scope_paths(self):
        root, rule_rel = _project()
        rule_state = spec_mod._state_of(root, rule_rel)
        index_rel = ".wf/spec/index.md"
        index_state = spec_mod._state_of(root, index_rel)
        plan = {"operation": "spec.update", "steps": [
            {"id": "change:0:disable", "kind": "change",
             "targets": [{"path": rule_rel,
                          "before": {"path": rule_rel, "exists": False, "digest": None},
                          "after": rule_state}]},
            {"id": f"sync:{index_rel}", "kind": "sync", "file": index_rel,
             "targets": [{"path": index_rel, "before": index_state,
                          "after": {"path": index_rel, "exists": True,
                                    "digest": "sha256:" + "0" * 64}}]}],
            "current_curation": [], "current_releases": []}
        task = {"id": "2026-test", "spec_update_pending": {
            "schema": 1, "operation": "spec.update", "action": {"id": "a"},
            "plan": plan}}
        self.assertIsNone(tasks._pending_operation(task))
        self.assertIsNone(tasks.knowledge_default(task))
        owned = scope._spec_update_paths(task, root)
        self.assertIn(rule_rel, owned)
        # 计划目标但尚未实际写入（当前内容不是预期后像）不得归本任务。
        self.assertNotIn(index_rel, owned)

    def test_unrelated_reference_disposition_rejected_with_allowed_paths(self):
        root, _rule_rel = _project()
        with open(os.path.join(root, ".wf", "spec", "rules", "other.md"), "w",
                  encoding="utf-8") as handle:
            handle.write(_rule("other"))
        change = {"operation": "disable", "old_paths": [".wf/spec/rules/other.md"],
                  "new_paths": [], "before_digests": ["sha256:" + "0" * 64],
                  "reference_dispositions": [{
                      "task_id": "2026-other", "path": ".wf/spec/rules/calc.md",
                      "released": {"decision": {"source": "human:tester",
                                                "choice": "release",
                                                "reason": "x"}}}]}
        with self.assertRaises(spec_mod.SpecError) as caught:
            spec_mod.validate_changes(root, [change], resume=False)
        self.assertEqual(caught.exception.code, "WF_RECORD_INVALID")
        self.assertEqual(caught.exception.facts["allowed_paths"],
                         [".wf/spec/rules/other.md"])


class MaintenanceAndUpgradeViewTest(unittest.TestCase):
    def test_corrupt_and_unknown_marker_preview_preserves_original(self):
        script = PAYLOAD / "bin" / "repair.py"
        module_spec = importlib.util.spec_from_file_location("wf_repair_view", script)
        repair = importlib.util.module_from_spec(module_spec)
        module_spec.loader.exec_module(repair)
        with tempfile.TemporaryDirectory() as root:
            marker = Path(root) / ".wf/.runtime/maintenance.json"
            marker.parent.mkdir(parents=True)
            for original, state in ((b"{broken", "corrupt"),
                                    (b'{"operation":"op","status":"unexpected"}', "unknown")):
                marker.write_bytes(original)
                preview = repair.build_preview(root, unset_python=False)
                self.assertEqual(preview["maintenance_state"]["state"], state)
                self.assertEqual(preview["selected_paths"], [".wf/.runtime/maintenance.json"])
                self.assertIn("不能自动清理", preview["intended_after"])
                self.assertIn("确认后备份原文", preview["intended_after"])
                self.assertEqual(marker.read_bytes(), original)

    def test_upgrade_preview_has_no_legacy_schema_scan(self):
        script = PAYLOAD / "install.py"
        module_spec = importlib.util.spec_from_file_location("wf_install_view", script)
        install = importlib.util.module_from_spec(module_spec)
        module_spec.loader.exec_module(install)
        self.assertFalse(hasattr(install, "schema_impact"))


if __name__ == "__main__":
    unittest.main()
