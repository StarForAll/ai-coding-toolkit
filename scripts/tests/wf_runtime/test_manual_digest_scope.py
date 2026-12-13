"""P3：manual/直验项的 content_digest 绑定粒度（盲审 A 修，2026-11-30）。

历史：决定须带 content_digest = 全任务交付摘要——无关修复（改一处错别字）使全部
人工验收回 not_run、逐条重签（修复循环中人工验收量按轮数×项数放大）。
本轮修订：验收项/manual 验证项可声明 `content_paths`（路径数组、须在交付集合内），
决定只绑这些路径的内容摘要；无声明保持全任务摘要（防旧结论沿用的动机不变）。
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, tasks  # noqa: E402


class _Ctx:
    def __init__(self, root):
        self.root = str(root)


class ContentDigestScopeTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "init"],
                       cwd=self.root, check=True,
                       env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})
        os.makedirs(os.path.join(self.root, "docs"), exist_ok=True)
        Path(self.root, "docs", "a.md").write_text("内容 A", encoding="utf-8")
        Path(self.root, "docs", "b.md").write_text("内容 B", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _task(self, delivery_paths):
        return {"id": "t1", "plan": {"touch_paths": ["docs/**"]},
                "curation": [], "delivery": {"paths": delivery_paths}}

    def _classified(self, paths):
        return {"buckets": {"a": [], "b": [], "c": [], "d": [], "e": [], "f": []},
                "external_changes": [], "governance": []}

    def test_declared_paths_digest_is_item_scoped(self):
        task = self._task(["docs/a.md", "docs/b.md"])
        ctx = _Ctx(self.root)
        declared = {"id": "a1", "content_paths": ["docs/a.md"]}
        item_digest = check._verification_content_digest(ctx, task, declared, default_digest="full-digest")
        self.assertNotEqual(item_digest, "full-digest")
        self.assertNotEqual(item_digest, None)

    def test_undeclared_falls_back_to_full_digest(self):
        task = self._task(["docs/a.md"])
        ctx = _Ctx(self.root)
        item_digest = check._verification_content_digest(ctx, task, {"id": "a1"}, default_digest="full-digest")
        self.assertEqual(item_digest, "full-digest")

    def test_out_of_delivery_paths_fall_back(self):
        # 声明的路径不在交付集合内（typo 或面外路径）→ 回退全任务摘要，不静默缩小绑定域
        task = self._task(["docs/a.md"])
        ctx = _Ctx(self.root)
        declared = {"id": "a1", "content_paths": ["docs/typo.md"]}
        item_digest = check._verification_content_digest(ctx, task, declared, default_digest="full-digest")
        self.assertEqual(item_digest, "full-digest")

    def test_partial_missing_paths_fall_back_with_visible_missing(self):
        # 2026-11-30 盲审 ②-3：声明中只要有一项不在交付集合，就不能按剩余子集静默绑定；
        # 回退全任务摘要并带可核对的 missing 列表。
        task = self._task(["docs/a.md", "docs/b.md"])
        ctx = _Ctx(self.root)
        declared = {"id": "a1", "content_paths": ["docs/a.md", "docs/typo.md"]}
        digest = check._verification_content_digest(ctx, task, declared, default_digest="full-digest")
        self.assertIsInstance(digest, check._ContentDigestFallback)
        self.assertEqual(str(digest), "full-digest")
        self.assertEqual(digest.fallback_missing, ["docs/typo.md"])
        self.assertEqual(digest.fallback_declared, ["docs/a.md", "docs/typo.md"])

    def test_all_missing_paths_fall_back_with_visible_missing(self):
        task = self._task(["docs/a.md"])
        ctx = _Ctx(self.root)
        declared = {"id": "a1", "content_paths": ["docs/x.md", "docs/y.md"]}
        digest = check._verification_content_digest(ctx, task, declared, default_digest="full-digest")
        self.assertIsInstance(digest, check._ContentDigestFallback)
        self.assertEqual(digest.fallback_missing, ["docs/x.md", "docs/y.md"])

    def test_item_digest_stable_when_other_path_changes(self):
        # P3 核心行为：b.md 修复不改变只绑 a.md 的项摘要
        task = self._task(["docs/a.md", "docs/b.md"])
        ctx = _Ctx(self.root)
        declared = {"id": "a1", "content_paths": ["docs/a.md"]}
        before = check._verification_content_digest(ctx, task, declared)
        Path(self.root, "docs", "b.md").write_text("修复后的 B", encoding="utf-8")
        after = check._verification_content_digest(ctx, task, declared)
        self.assertEqual(before, after)
        # 全任务摘要必须变化（对照：证明绑定粒度确实不同）
        full_before = check._verification_content_digest(ctx, task, {"id": "a1"})
        self.assertNotEqual(full_before, after)

    def test_item_digest_changes_when_own_path_changes(self):
        task = self._task(["docs/a.md"])
        ctx = _Ctx(self.root)
        declared = {"id": "a1", "content_paths": ["docs/a.md"]}
        before = check._verification_content_digest(ctx, task, declared)
        Path(self.root, "docs", "a.md").write_text("改过的 A", encoding="utf-8")
        after = check._verification_content_digest(ctx, task, declared)
        self.assertNotEqual(before, after)


class PlanBlockContentPathsValidationTest(unittest.TestCase):
    def _block(self, acceptance=None, verifications=None):
        return {"schema_version": 1, "touch_paths": [],
                "acceptance": acceptance if acceptance is not None else [],
                "verifications": verifications if verifications is not None else []}

    def test_valid_content_paths_pass(self):
        block = self._block(
            acceptance=[{"id": "a1", "statement": "s", "verification_ids": [],
                         "content_paths": ["docs/a.md"]}],
            verifications=[{"id": "v1", "invocation": {"kind": "manual", "criterion": "c"},
                            "content_paths": ["docs/a.md"], "consume_at": "check", "required": True}])
        self.assertEqual(tasks.validate_plan_block(block), [])

    def test_empty_or_non_array_rejected(self):
        block = self._block(
            acceptance=[{"id": "a1", "statement": "s", "verification_ids": [],
                         "content_paths": []}])
        self.assertTrue(any("content_paths must be a non-empty array" in e
                            for e in tasks.validate_plan_block(block)))
        block2 = self._block(
            acceptance=[{"id": "a1", "statement": "s", "verification_ids": [],
                         "content_paths": "docs/a.md"}])
        self.assertTrue(any("content_paths must be a non-empty array" in e
                            for e in tasks.validate_plan_block(block2)))

    def test_unsafe_path_rejected(self):
        block = self._block(
            acceptance=[{"id": "a1", "statement": "s", "verification_ids": [],
                         "content_paths": ["../escape.md"]}])
        self.assertTrue(any("not a safe path" in e for e in tasks.validate_plan_block(block)))


if __name__ == "__main__":
    unittest.main()


class FallbackVisibilityTest(unittest.TestCase):
    """B2 附带：声明路径全不在交付集合时回退必须可标记（不静默缩小绑定域）。"""

    def test_fallback_is_str_compatible_and_carries_facts(self):
        from wflib import check as _check
        fallback = _check._ContentDigestFallback("full-digest", {"id": "a1", "content_paths": ["x.md"]})
        self.assertEqual(fallback, "full-digest")
        self.assertEqual(fallback.fallback_item, "a1")
        self.assertEqual(fallback.fallback_declared, ["x.md"])

    def test_delivery_facts_projects_item_digests(self):
        import subprocess as _sp
        from wflib import cli as _cli, fingerprint as _fp
        with tempfile.TemporaryDirectory() as _root:
            _sp.run(["git", "init", "-q"], cwd=_root, check=True)
            _sp.run(["git", "commit", "-q", "--allow-empty", "-m", "init"], cwd=_root, check=True,
                    env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                         "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})
            os.makedirs(os.path.join(_root, "docs"), exist_ok=True)
            Path(_root, "docs", "a.md").write_text("A", encoding="utf-8")
            task = {"id": "t1", "plan": {"touch_paths": ["docs/**"],
                                         "verifications": [{"id": "v1", "content_paths": ["docs/a.md"]}],
                                         "acceptance": [{"id": "a1", "statement": "s", "verification_ids": []}]}}
            from wflib import check as _check
            facts = _cli._delivery_facts(_Ctx(_root), task, _check, _fp)
            self.assertIn("item_content_digests", facts)
            self.assertIn("v1", facts["item_content_digests"])


class TemplateMarkerCodeExclusionTest(unittest.TestCase):
    """交接盲走 P1：行内代码/围栏中的占位语法是讨论正文，不是未填占位。"""

    def test_plain_marker_is_detected(self):
        from wflib import templates as _t
        self.assertEqual(_t.find_markers("目标 {{WF_REQUIRED:goal}}"), [("goal", 3)])

    def test_inline_code_discussion_is_not_a_marker(self):
        from wflib import templates as _t
        self.assertEqual(_t.find_markers("文件不得残留 `{{WF_REQUIRED:...}}` 字面量"), [])

    def test_fenced_block_is_not_markers(self):
        from wflib import templates as _t
        self.assertEqual(_t.find_markers("```\n{{WF_REQUIRED:x}}\n```"), [])

    def test_real_template_still_reports_its_own_markers(self):
        from wflib import templates as _t
        import pathlib
        # 路径按仓库根解析，不按 CWD：此前用相对路径，从 `scripts/tests` 跑时必然
        # FileNotFoundError（同一测试在不同 CWD 下结论不同，等于没有断言）。
        prd = pathlib.Path(REPO / "docs/workflows/wf/payload/templates/task/prd.md").read_text(
            encoding="utf-8")
        markers = _t.find_markers(prd)
        self.assertTrue(markers, "模板自身的占位必须仍被检出")
