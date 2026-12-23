"""rules_digest / judgment_digest 的多份实现必须一致（P3）：运行时、install.py、开发态部署共用同一算法。

`assets.py` 是唯一的算法源；`install.py` 自含一份以便独立运行；`wf_release_common.py`
只是转发 `assets`。这里直接比对独立实现与运行时实现，防止分叉。
"""

import importlib.util
import json
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
PAYLOAD = os.path.join(ROOT, "docs", "workflows", "wf", "payload")
MANIFEST = os.path.join(ROOT, "docs", "workflows", "wf", "dev-manifest.json")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RulesDigestParityTest(unittest.TestCase):
    def setUp(self):
        import sys

        sys.path.insert(0, os.path.join(PAYLOAD, "lib"))
        self.addCleanup(lambda: sys.path.remove(os.path.join(PAYLOAD, "lib")))

    def test_install_matches_runtime(self):
        import sys
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import wf_release_common as common
        from wflib import assets as wf_assets

        manifest = common.build_manifest("0.0.0-dev", common.load_dev_manifest())
        installed = _load("wf_install_rules", os.path.join(PAYLOAD, "install.py"))
        self.assertEqual(installed.compute_rules_digest(manifest), wf_assets.compute_rules_digest(manifest))
        self.assertEqual(installed.compute_judgment_digest(manifest),
                         wf_assets.compute_judgment_digest(manifest))

    def test_digest_is_domain_separated(self):
        from wflib import assets as wf_assets

        with open(MANIFEST, encoding="utf-8") as stream:
            manifest = json.load(stream)
        digest = wf_assets.compute_rules_digest(manifest)
        self.assertTrue(digest.startswith("sha256:"))

    def test_build_manifest_declares_both_identity_digests(self):
        import sys

        sys.path.insert(0, str(os.path.join(ROOT, "scripts")))
        import wf_release_common as common
        from wflib import assets as wf_assets

        manifest = common.build_manifest("0.0.0-dev", common.load_dev_manifest())
        self.assertEqual(manifest["compatibility"]["judgment_digest"],
                         wf_assets.compute_judgment_digest(manifest))
        self.assertEqual(manifest["compatibility"]["rules_digest"],
                         wf_assets.compute_rules_digest(manifest))
        by_kind = {asset.get("kind"): asset.get("judgment")
                   for asset in manifest["assets"]}
        self.assertIs(by_kind.get("lib"), True)
        self.assertIs(by_kind.get("workflow"), False)
        self.assertIs(by_kind.get("skill"), False)

    def test_judgment_digest_ignores_guidance_docs_but_covers_runtime_rules(self):
        from wflib import assets as wf_assets

        manifest = {
            "schema_version": 1,
            "compatibility": {"python_min": {"major": 3, "minor": 11}},
            "assets": [
                {"source_path": "payload/lib/a.py", "target_class": "project_wf",
                 "target_relative": ".wf/lib/wflib/a.py", "kind": "lib",
                 "judgment": True, "digest": "sha256:" + "1" * 64},
                {"source_path": "payload/workflows/a.md", "target_class": "project_wf",
                 "target_relative": ".wf/workflows/a.md", "kind": "workflow",
                 "judgment": False, "digest": "sha256:" + "2" * 64},
                {"source_path": "skills/wf-start/SKILL.md", "target_class": "skill_root",
                 "target_relative": "wf-start/SKILL.md", "kind": "skill",
                 "judgment": False, "digest": "sha256:" + "3" * 64},
            ],
            "required_steps": [], "template_markers": {}, "gitignore_managed": {},
        }
        base = wf_assets.compute_judgment_digest(manifest)
        doc_changed = json.loads(json.dumps(manifest))
        doc_changed["assets"][1]["digest"] = "sha256:" + "4" * 64
        skill_changed = json.loads(json.dumps(manifest))
        skill_changed["assets"][2]["digest"] = "sha256:" + "5" * 64
        rule_changed = json.loads(json.dumps(manifest))
        rule_changed["assets"][0]["digest"] = "sha256:" + "6" * 64
        self.assertEqual(wf_assets.compute_judgment_digest(doc_changed), base)
        self.assertEqual(wf_assets.compute_judgment_digest(skill_changed), base)
        self.assertNotEqual(wf_assets.compute_judgment_digest(rule_changed), base)

    def test_effective_rule_version_ignores_guidance_installed_assets(self):
        from wflib import assets as wf_assets

        manifest = {
            "schema_version": 1,
            "compatibility": {"judgment_digest": "sha256:" + "a" * 64},
            "assets": [
                {"target_class": "project_wf", "target_relative": ".wf/lib/a.py",
                 "kind": "lib", "judgment": True},
                {"target_class": "project_wf", "target_relative": ".wf/workflows/a.md",
                 "kind": "workflow", "judgment": False},
                {"target_class": "skill_root", "target_relative": "wf-start/SKILL.md",
                 "kind": "skill", "judgment": False},
            ],
        }
        entries = [
            {"root_ref": "project", "target_relative": ".wf/lib/a.py", "kind": "lib",
             "executable": False, "exists": True, "digest": "sha256:" + "1" * 64, "judgment": True},
            {"root_ref": "project", "target_relative": ".wf/workflows/a.md", "kind": "workflow",
             "executable": False, "exists": True, "digest": "sha256:" + "2" * 64, "judgment": False},
            {"root_ref": ".agents/skills", "target_relative": "wf-start/SKILL.md", "kind": "skill",
             "executable": False, "exists": True, "digest": "sha256:" + "3" * 64, "judgment": False},
        ]
        base = wf_assets.effective_rule_version(manifest, entries)
        doc_changed = json.loads(json.dumps(entries))
        doc_changed[1]["digest"] = "sha256:" + "4" * 64
        skill_changed = json.loads(json.dumps(entries))
        skill_changed[2]["digest"] = "sha256:" + "5" * 64
        rule_changed = json.loads(json.dumps(entries))
        rule_changed[0]["digest"] = "sha256:" + "6" * 64
        self.assertEqual(wf_assets.effective_rule_version(manifest, doc_changed), base)
        self.assertEqual(wf_assets.effective_rule_version(manifest, skill_changed), base)
        self.assertNotEqual(wf_assets.effective_rule_version(manifest, rule_changed), base)


if __name__ == "__main__":
    unittest.main()
