"""框架自有资产不得成为任务交付面（设计稿 §7.1、机制稿 K5）。

批准/开工时能由登记表稳定判断：`.wf/` 下非项目数据、以及安装记录登记的投放目标
（含平台 skill 副本）都不是任务交付。此前只有 wf-continue 的指引，计划可以获批去改
一份按 K5 永远不会被 Check 覆盖、不会进提交的安装副本（2026-12-02 四轮审查）。
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import paths  # noqa: E402


class FrameworkAssetGuardTest(unittest.TestCase):
    def test_project_data_is_allowed(self):
        allowed = [".wf/spec/**", ".wf/spec/rules/a.md", ".wf/baseline.md",
                   ".wf/project-config.json", ".wf/tasks/**", ".wf/user-workflows/**",
                   "pkg/**", "docs/a.md", "**/*.py", "**"]
        self.assertEqual(paths.framework_asset_touch_errors(allowed), [])

    def test_framework_assets_are_rejected(self):
        for pattern in (".wf/lib/wflib/check.py", ".wf/workflows/task-flow.md",
                        ".wf/templates/task/prd.md", ".wf/**", ".wf",
                        ".wf/lib/wflib/new_module.py"):
            with self.subTest(pattern=pattern):
                errors = paths.framework_asset_touch_errors([pattern])
                self.assertEqual(len(errors), 1, errors)
                self.assertIn("not a task deliverable", errors[0][1])

    def test_installed_skill_target_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".wf/install").mkdir(parents=True)
            (root / ".wf/install/installation.json").write_text(json.dumps({
                "assets": [{"target": "wf-start/SKILL.md", "root_ref": str(root / ".agents/skills")}]
            }), encoding="utf-8")
            errors = paths.framework_asset_touch_errors(
                [".agents/skills/wf-start/SKILL.md"], str(root))
            self.assertEqual(len(errors), 1, errors)
            self.assertEqual(paths.framework_asset_touch_errors(
                [".wf/spec/**"], str(root)), [])

    def test_touch_path_errors_include_the_guard(self):
        errors = paths.touch_path_errors([".wf/lib/wflib/check.py", "pkg/**"])
        self.assertEqual([entry for entry, _reason in errors], [".wf/lib/wflib/check.py"])


if __name__ == "__main__":
    unittest.main()
