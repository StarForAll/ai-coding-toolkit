"""模板占位双向核对（机制稿 §10.2）：清单声明 ↔ 发行模板实际位点。

历史状态：机制稿要求自检双向枚举 `template_markers.uses` 与模板实际占位，漏登记/
悬空/重复位置使模板不可用；实现只有未被消费的 `templates.double_check`（集合比较，
会漏「重复位置」与 JSON pointer），没有可达执行入口（审计 F5）。

现在：`payload/install.py::template_marker_problems` 在发行校验（`verify_assets`，安装与
升级共用入口）里执行，拒绝漏登记、悬空、重复声明、重复位置、selector/format 失配、
模板不在 assets、模板不可读。本文件钉住三件事：

① 安装器与运行时 `wflib/templates` 的扫描语义一致（parity，防止两处分叉）；
② 当前发行清单（真实模板字节）通过双向核对；
③ 每类不一致都真的被拒绝——正常清单成立不能证明拒绝路径已交付。
"""

import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
PAYLOAD = REPO / "docs" / "workflows" / "wf" / "payload"
RELEASE = REPO / "docs" / "workflows" / "wf-release"
sys.path.insert(0, str(PAYLOAD / "lib"))

from wflib import templates as wf_templates  # noqa: E402


def _load_installer():
    spec = importlib.util.spec_from_file_location("wf_install_markers", PAYLOAD / "install.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


install = _load_installer()
FORMATS = [dict(item) for item in wf_templates.FORMATS]


def _use(path, kind, value):
    return {"template_path": path, "selector": {"kind": kind, "value": value},
            "format_id": "required-field" if kind == "markdown_marker" else "required-value",
            "required": True}


def _fake_release(files):
    """最小发行树：只登记模板资产（双向核对不需要摘要/清单其它键）。"""
    root = tempfile.mkdtemp(prefix="wf-template-release-")
    assets = []
    for rel, text in files.items():
        path = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        assets.append({"source_path": rel, "target_class": "project_wf",
                       "target_relative": ".wf/templates/" + os.path.basename(rel),
                       "kind": "template", "file_kind": "file",
                       "digest": "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest(),
                       "executable": False, "required": True})
    return root, assets


def _manifest(assets, uses, formats=None):
    return {"assets": assets,
            "template_markers": {"formats": formats or [dict(item) for item in FORMATS],
                                 "uses": uses}}


def _reasons(problems):
    return sorted({item.get("reason") for item in problems
                   if isinstance(item.get("reason"), str)})


class MarkerScanParityTest(unittest.TestCase):
    def test_markdown_scanner_matches_runtime(self):
        corpus = [
            "目标 {{WF_REQUIRED:goal}}",
            "文件不得残留 `{{WF_REQUIRED:...}}` 字面量",
            "```\n{{WF_REQUIRED:x}}\n```",
            "a\n```\n{{WF_REQUIRED:y}}\n```\nb {{WF_REQUIRED:z}}",
            "{{WF_REQUIRED:a}} {{WF_REQUIRED:a}}",
            "`{{WF_REQUIRED:a}}` and {{WF_REQUIRED:b}}",
            "`a` {{WF_REQUIRED:x}} `y {{WF_REQUIRED:z}}`",
            "{{WF_REQUIRED:非ascii}} {{WF_REQUIRED:ok-field_2}}",
            "",
        ]
        for text in corpus:
            runtime = [f"{{{{WF_REQUIRED:{field}}}}}" for field, _offset in
                       wf_templates.find_markers(text)]
            self.assertEqual(install.template_markers(text), runtime,
                             f"markdown 扫描分叉：{text!r}")

    def test_json_scanner_matches_runtime(self):
        values = [
            "__WF_REQUIRED__",
            " __WF_REQUIRED__ ",
            {"a": "__WF_REQUIRED__", "b": ["__WF_REQUIRED__", "keep"]},
            {"nested": {"deeper": {"x": "__WF_REQUIRED__"}}},
            ["__WF_REQUIRED__ x", "{{WF_REQUIRED:a}}"],
            {"unicode": "占位"},
        ]
        for value in values:
            self.assertEqual(install.template_value_markers(value),
                             wf_templates.find_value_markers(value),
                             f"JSON 扫描分叉：{value!r}")


class RealReleaseManifestTest(unittest.TestCase):
    def setUp(self):
        with open(RELEASE / "wf-release.json", encoding="utf-8") as handle:
            self.manifest = json.load(handle)

    def test_current_release_passes_bidirectional_check(self):
        self.assertEqual(install.template_marker_problems(str(RELEASE), self.manifest), [],
                         "当前发行清单必须通过双向核对，否则修复本身造成发行阻塞")

    def test_verify_assets_is_clean_for_current_release(self):
        self.assertEqual(install.verify_assets(str(RELEASE), self.manifest), [],
                         "发行校验（安装/升级入口）对当前发行树必须无问题")

    def test_verify_assets_reports_template_problems(self):
        mutated = json.loads(json.dumps(self.manifest))
        mutated["template_markers"]["uses"][0]["selector"]["value"] = "{{WF_REQUIRED:missing-field}}"
        problems = install.verify_assets(str(RELEASE), mutated)
        reasons = _reasons(problems)
        self.assertTrue({"unregistered marker", "dangling use (selector not found)"} <= set(reasons),
                        f"清单与模板不一致必须被发行校验拒绝：{reasons}")


class TemplateProblemRejectionTest(unittest.TestCase):
    def test_leak_registration_is_rejected(self):
        root, assets = _fake_release({"tpl/a.md": "{{WF_REQUIRED:x}}\n"})
        manifest = _manifest(assets, [])
        reasons = _reasons(install.template_marker_problems(root, manifest))
        self.assertEqual(reasons, ["unregistered marker"])

    def test_dangling_use_is_rejected(self):
        root, assets = _fake_release({"tpl/a.md": "{{WF_REQUIRED:x}}\n"})
        manifest = _manifest(assets, [_use(".wf/templates/a.md", "markdown_marker",
                                           "{{WF_REQUIRED:y}}")])
        reasons = _reasons(install.template_marker_problems(root, manifest))
        self.assertIn("dangling use (selector not found)", reasons)

    def test_duplicate_declaration_and_position_are_rejected(self):
        root, assets = _fake_release({"tpl/a.md": "{{WF_REQUIRED:x}} {{WF_REQUIRED:x}}\n"})
        manifest = _manifest(assets, [_use(".wf/templates/a.md", "markdown_marker",
                                           "{{WF_REQUIRED:x}}")] * 2)
        reasons = _reasons(install.template_marker_problems(root, manifest))
        self.assertIn("duplicate use declaration", reasons)
        self.assertIn("duplicate marker position", reasons)

    def test_template_must_be_a_registered_template_asset(self):
        root, assets = _fake_release({"tpl/a.md": "{{WF_REQUIRED:x}}\n"})
        manifest = _manifest(assets, [_use(".wf/templates/other.md", "markdown_marker",
                                           "{{WF_REQUIRED:x}}")])
        reasons = _reasons(install.template_marker_problems(root, manifest))
        self.assertIn("template is not a registered template asset", reasons)
        self.assertIn("dangling use (selector not found)", reasons)

    def test_format_and_selector_must_agree(self):
        root, assets = _fake_release({"tpl/a.md": "{{WF_REQUIRED:x}}\n"})
        use = _use(".wf/templates/a.md", "markdown_marker", "{{WF_REQUIRED:x}}")
        use["format_id"] = "required-value"
        manifest = _manifest(assets, [use])
        reasons = _reasons(install.template_marker_problems(root, manifest))
        self.assertIn("format_id/selector mismatch (expect required-field)", reasons)

    def test_unknown_selector_kind_is_rejected(self):
        root, assets = _fake_release({"tpl/a.md": "{{WF_REQUIRED:x}}\n"})
        use = _use(".wf/templates/a.md", "markdown_marker", "{{WF_REQUIRED:x}}")
        use["selector"]["kind"] = "regex"
        manifest = _manifest(assets, [use])
        reasons = _reasons(install.template_marker_problems(root, manifest))
        self.assertIn("selector kind is not json_pointer/markdown_marker", reasons)

    def test_formats_must_be_the_fixed_pair(self):
        root, assets = _fake_release({"tpl/a.md": "{{WF_REQUIRED:x}}\n"})
        manifest = _manifest(assets, [], formats=[{"id": "required-field",
                                                   "pattern": "{{REQUIRED}}"}])
        reasons = _reasons(install.template_marker_problems(root, manifest))
        self.assertIn("formats must be the fixed required-field/required-value pair", reasons)

    def test_json_pointer_must_resolve_to_the_value_marker(self):
        root, assets = _fake_release({"tpl/b.json": '{"a": {"b": "__WF_REQUIRED__"}}\n'})
        manifest = _manifest(assets, [_use(".wf/templates/b.json", "json_pointer", "/a/c")])
        reasons = _reasons(install.template_marker_problems(root, manifest))
        self.assertIn("unregistered marker", reasons)
        self.assertIn("dangling use (selector not found)", reasons)

    def test_unreadable_template_is_rejected(self):
        root, assets = _fake_release({"tpl/a.md": "{{WF_REQUIRED:x}}\n"})
        os.remove(os.path.join(root, "tpl", "a.md"))
        manifest = _manifest(assets, [_use(".wf/templates/a.md", "markdown_marker",
                                           "{{WF_REQUIRED:x}}")])
        reasons = _reasons(install.template_marker_problems(root, manifest))
        self.assertIn("template not readable in the release tree", reasons)
        self.assertIn("dangling use (selector not found)", reasons)


if __name__ == "__main__":
    unittest.main()
