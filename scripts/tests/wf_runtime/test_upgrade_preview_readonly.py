"""升级预览只读：在途任务/writer 缺失只作事实，应用才阻断。"""

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
INSTALL = REPO / "docs/workflows/wf/payload/install.py"


def _install_module():
    spec = importlib.util.spec_from_file_location("wf_install_preview", INSTALL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class UpgradePreviewReadonlyTest(unittest.TestCase):
    def test_writer_missing_is_not_a_problem(self):
        install = _install_module()
        with tempfile.TemporaryDirectory() as root:
            tasks = Path(root) / ".wf" / "tasks" / "t1"
            tasks.mkdir(parents=True)
            (tasks / "task.json").write_text(json.dumps(
                {"id": "t1", "status": "in_progress", "paused": False}), encoding="utf-8")
            problems, wip, writer = install.upgrade_prerequisites(root)
        self.assertTrue(any("active task not paused" in json.dumps(p) for p in problems))
        self.assertFalse(any("writer" in json.dumps(p) for p in problems), problems)
        self.assertIsNone(writer)

    def test_preview_does_not_block_on_apply_preconditions(self):
        source = INSTALL.read_text(encoding="utf-8")
        self.assertIn('if getattr(args, "apply", False) and problems:', source)
        self.assertIn('"apply_preconditions"', source)


if __name__ == "__main__":
    unittest.main()
