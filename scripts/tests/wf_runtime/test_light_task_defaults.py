"""轻量任务的机制默认（2026-11-30 人裁 A）。

轻量任务不再为“无规则可策展”“无知识可处置”支付两条固定命令：
- 开工时机制按与 Check 相同的 spec.match 重算批准触碰面；无命中则记
  curation_declared_none（purpose 标 auto，facts 可见），有命中仍要求逐条策展；
- Check 收尾无知识提议（未写 knowledge 或 changes 为空）时自动记 no-update，
  有 proposed changes 时仍走 task-knowledge。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import spec as spec_mod  # noqa: E402
from wflib import tasks  # noqa: E402


class _Ctx:
    def __init__(self, root="/tmp/does-not-matter"):
        self.root = root


def _task(complexity="light", touch=("docs/a.md",), **extra):
    task = {"id": "t1", "plan": {"complexity": complexity, "touch_paths": list(touch)}}
    task.update(extra)
    return task


class LightCurationDefaultTest(unittest.TestCase):
    def setUp(self):
        self._orig_all = spec_mod.all_specs
        self._orig_match = spec_mod.match

    def tearDown(self):
        spec_mod.all_specs = self._orig_all
        spec_mod.match = self._orig_match

    def _specs(self, paths=("x",), matched=None):
        spec_mod.all_specs = lambda root: list(paths)
        matched = matched or []
        spec_mod.match = lambda root, planned: ([{"path": p} for p in matched], [])

    def test_no_match_light_records_auto_none(self):
        self._specs(matched=[])
        default = tasks.curation_default(_Ctx(), _task())
        self.assertIsNotNone(default)
        self.assertTrue(default["auto"])
        self.assertIn("无规则", default["purpose"])

    def test_match_still_requires_explicit_curation(self):
        self._specs(matched=["x"])
        self.assertIsNone(tasks.curation_default(_Ctx(), _task()))

    def test_complex_task_gets_same_default(self):
        # 2026-11-30 人裁：同一可计算事实不再按复杂度分流
        self._specs(matched=[])
        self.assertIsNotNone(tasks.curation_default(_Ctx(), _task(complexity="complex")))

    def test_no_specs_in_project_needs_no_declaration(self):
        self._specs(paths=())
        self.assertIsNone(tasks.curation_default(_Ctx(), _task()))

    def test_existing_declaration_or_curation_is_kept(self):
        self._specs(matched=[])
        self.assertIsNone(tasks.curation_default(_Ctx(), _task(curation=[{"path": "x"}])))
        self.assertIsNone(tasks.curation_default(
            _Ctx(), _task(curation_declared_none={"purpose": "人已声明"})))


class KnowledgeDefaultTest(unittest.TestCase):
    def test_without_proposals_records_no_update(self):
        default = tasks.knowledge_default(_task())
        self.assertEqual(default["decision"], "no-update")
        self.assertEqual(default["changes"], [])
        self.assertEqual(default["default"], "no-proposals")

    def test_complex_task_gets_same_default(self):
        # 2026-12-07：空处置不值得一条固定命令，复杂任务与轻量同一口径
        self.assertEqual(tasks.knowledge_default(_task(complexity="complex"))["decision"],
                         "no-update")

    def test_proposed_changes_still_go_through_task_knowledge(self):
        task = _task(knowledge={"decision": None, "changes": [{"path": "x"}]})
        self.assertIsNone(tasks.knowledge_default(task))

    def test_existing_disposition_is_kept(self):
        task = _task(knowledge={"decision": "no-update", "changes": []})
        self.assertIsNone(tasks.knowledge_default(task))

    def test_actual_spec_update_blocks_the_default(self):
        # 2026-11-30 盲审 1-3：spec-update 是实际知识变更；字段缺失不等于“无更新”
        task = _task(knowledge_activity=[{"operation": "spec.update", "changes": []}])
        self.assertIsNone(tasks.knowledge_default(task))


if __name__ == "__main__":
    unittest.main()
