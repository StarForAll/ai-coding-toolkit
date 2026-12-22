"""安装器托管段只来自发行清单（`gitignore_managed` 是忽略集合的唯一枚举）。

此前 `managed_segment()` 留了一份两行回退，与清单五条不同源；回退会静默写出半个托管段。
本用例断言：有登记 → 原样输出；缺登记 → 明确抛错（由主流程转 `WF_ASSET_DECISION`）。
"""

import importlib.util
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
INSTALL = REPO / "docs" / "workflows" / "wf" / "payload" / "install.py"


def _install_module():
    spec = importlib.util.spec_from_file_location("wf_install_under_test", INSTALL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ManagedSegmentTest(unittest.TestCase):
    def test_segment_comes_from_manifest_only(self):
        module = _install_module()
        manifest = {"gitignore_managed": {"begin_marker": "# begin",
                                          "lines": ["/.wf/.runtime/", "/.wf/writer.json"],
                                          "end_marker": "# end"}}
        self.assertEqual(module.managed_segment(manifest),
                         "# begin\n/.wf/.runtime/\n/.wf/writer.json\n# end")

    def test_missing_registration_is_refused(self):
        module = _install_module()
        for manifest in ({}, {"gitignore_managed": {"lines": []}},
                         {"gitignore_managed": {"lines": ["/x"], "begin_marker": ""}}):
            with self.assertRaises(ValueError):
                module.managed_segment(manifest)

    def test_upgrade_rewrites_only_previously_managed_segment(self):
        module = _install_module()
        old_manifest = {"gitignore_managed": {
            "begin_marker": "# begin", "end_marker": "# end",
            "lines": ["/old/"]}}
        new_manifest = {"gitignore_managed": {
            "begin_marker": "# begin", "end_marker": "# end",
            "lines": ["/old/", "/new-check-logs/"]}}
        with tempfile.TemporaryDirectory(prefix="wf-gitignore-") as tmp:
            path = Path(tmp, ".gitignore")
            path.write_text("user-before\n# begin\n/old/\n# end\nuser-after\n",
                            encoding="utf-8")
            plan = module.plan_gitignore(tmp, new_manifest,
                                         previous_manifest=old_manifest)
            self.assertEqual(plan["action"], "updated")
            applied = module.apply_gitignore(tmp, new_manifest, plan)
            self.assertEqual(applied["action"], "updated")
            self.assertEqual(
                path.read_text(encoding="utf-8"),
                "user-before\n# begin\n/old/\n/new-check-logs/\n# end\nuser-after\n")

            path.write_text("user-before\n# begin\n/custom/\n# end\nuser-after\n",
                            encoding="utf-8")
            before = path.read_text(encoding="utf-8")
            conflict = module.plan_gitignore(tmp, new_manifest,
                                             previous_manifest=old_manifest)
            self.assertEqual(conflict["action"], "conflict")
            module.apply_gitignore(tmp, new_manifest, conflict)
            self.assertEqual(path.read_text(encoding="utf-8"), before)

    def test_previous_manifest_requires_matching_installation_digest(self):
        module = _install_module()
        with tempfile.TemporaryDirectory(prefix="wf-gitignore-prev-") as tmp:
            install_dir = Path(tmp, ".wf", "install")
            install_dir.mkdir(parents=True)
            manifest_path = install_dir / "release-manifest.json"
            manifest_path.write_text('{"gitignore_managed": {"lines": []}}',
                                     encoding="utf-8")
            digest = module.file_digest(str(manifest_path))
            self.assertIsNotNone(module._gitignore_previous_manifest(
                tmp, {"manifest_digest": digest}))
            self.assertIsNone(module._gitignore_previous_manifest(
                tmp, {"manifest_digest": "sha256:" + "0" * 64}))


if __name__ == "__main__":
    unittest.main()
