"""Build-time docs consistency check: current docs pass; a known drift is caught."""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "validate-wf-docs.py"


def _load():
    spec = importlib.util.spec_from_file_location("wf_docs_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WfDocsConsistencyTest(unittest.TestCase):
    def test_current_docs_are_consistent(self):
        result = _load().run()
        self.assertTrue(result["ok"], result["problems"])

    def test_mechanism_body_keeps_debug_ruling_historical_only(self):
        """R2：正文只留失败计数/诊断提醒；旧裁定 schema 只在 §13.2。"""
        text = (REPO / "docs" / "workflows" / "wf-framework-mechanism.md").read_text(
            encoding="utf-8")
        body, _sep, history = text.partition("## 13. 历史机制")
        offenders = [line for line in body.splitlines()
                     if "debug-ruling" in line and "退役" not in line]
        self.assertEqual(offenders, [])
        self.assertIn("### 13.2 debug-ruling 裁定与倍数", history)

    def test_known_drift_is_detected(self):
        module = _load()
        with tempfile.TemporaryDirectory() as root:
            docs = Path(root)
            (docs / "bad.md").write_text("# bad\n默认要两份\n", encoding="utf-8")
            old_workflows, old_skills, old_design = (
                module.WORKFLOWS, module.SKILLS, module.DESIGN)
            try:
                module.WORKFLOWS = docs
                module.SKILLS = docs
                module.DESIGN = docs / "bad.md"
                result = module.run()
            finally:
                module.WORKFLOWS, module.SKILLS, module.DESIGN = (
                    old_workflows, old_skills, old_design)
        self.assertFalse(result["ok"])
        self.assertTrue(any(item["reason"] == "review default two"
                            for item in result["problems"]), result["problems"])


if __name__ == "__main__":
    unittest.main()