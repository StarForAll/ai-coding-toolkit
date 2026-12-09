"""打包期的模板占位核对（机制稿 §10.2）：坏清单在发行前失败。

历史状态：安装/升级入口的双向校验已生效，但打包器只生成 `template_markers.uses`，
不核对生成结果——重复一个占位符仍能打出清单，直到目标项目安装才被拒绝（2026-12-09 复核）。

现在：`build-wf-release.py::build()` 在写完发行树后调用 `verify_template_markers`，
它复用安装器的 `template_marker_problems`（同一实现），坏清单直接 `BuildError`。
本文件钉：① 复用同一实现；② 重复位置/漏登记在打包期被拒；③ `build()` 确实调用它。
"""

import ast
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
BUILD = REPO / "scripts" / "build-wf-release.py"


def _load_build():
    spec = importlib.util.spec_from_file_location("wf_build_release_gate", BUILD)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_mod = _load_build()


def _manifest(uses):
    return {
        "assets": [{"source_path": "wf-release/templates/a.md",
                    "target_class": "project_wf",
                    "target_relative": ".wf/templates/a.md",
                    "kind": "template", "file_kind": "file",
                    "digest": "sha256:" + "0" * 64, "executable": False, "required": True}],
        "template_markers": {
            "formats": [{"id": "required-field", "pattern": "{{WF_REQUIRED:<field>}}"},
                        {"id": "required-value", "pattern": "__WF_REQUIRED__"}],
            "uses": uses,
        },
    }


def _use(value="x"):
    return {"template_path": ".wf/templates/a.md",
            "selector": {"kind": "markdown_marker", "value": f"{{{{WF_REQUIRED:{value}}}}}"},
            "format_id": "required-field", "required": True}


def _release(template_text):
    root = tempfile.mkdtemp(prefix="wf-build-gate-")
    path = os.path.join(root, "wf-release", "templates", "a.md")
    os.makedirs(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(template_text)
    return root


class BuildTemplateGateTest(unittest.TestCase):
    def test_clean_manifest_passes(self):
        root = _release("{{WF_REQUIRED:x}}\n")
        self.assertIsNone(build_mod.verify_template_markers(root, _manifest([_use()])))

    def test_duplicate_position_fails_at_build_time(self):
        root = _release("{{WF_REQUIRED:x}} {{WF_REQUIRED:x}}\n")
        with self.assertRaises(build_mod.BuildError) as caught:
            build_mod.verify_template_markers(root, _manifest([_use()]))
        self.assertIn("template markers inconsistent", str(caught.exception))

    def test_unregistered_marker_fails_at_build_time(self):
        root = _release("{{WF_REQUIRED:x}} {{WF_REQUIRED:y}}\n")
        with self.assertRaises(build_mod.BuildError):
            build_mod.verify_template_markers(root, _manifest([_use()]))

    def test_check_reuses_the_installer_implementation(self):
        calls = {}

        class FakeInstaller:
            def template_marker_problems(self, root, manifest):
                calls["args"] = (root, manifest)
                return []

        original = build_mod._load_installer
        build_mod._load_installer = lambda: FakeInstaller()
        try:
            manifest = _manifest([])
            build_mod.verify_template_markers("/tmp/release", manifest)
        finally:
            build_mod._load_installer = original
        self.assertEqual(calls.get("args"), ("/tmp/release", manifest))


class BuildWiringTest(unittest.TestCase):
    def test_build_calls_the_template_gate(self):
        tree = ast.parse(BUILD.read_text(encoding="utf-8"))
        build = next(node for node in tree.body
                     if isinstance(node, ast.FunctionDef) and node.name == "build")
        calls = [node.lineno for node in ast.walk(build)
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                 and node.func.id == "verify_template_markers"]
        self.assertTrue(calls, "`build()` 必须调用 verify_template_markers")
        manifest_writes = [node.lineno for node in ast.walk(build)
                           if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                           and node.func.attr == "write_json"]
        self.assertTrue(manifest_writes)
        self.assertLess(min(calls), min(manifest_writes),
                        "模板核对必须先于清单落盘（坏清单不写出）")


if __name__ == "__main__":
    unittest.main()
