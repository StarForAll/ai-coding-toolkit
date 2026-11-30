"""touch_path_errors 的符号链接真实落点检查（2026-11-30 盲审 r4-7-5）。"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import paths  # noqa: E402


class TouchPathSymlinkTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.root = base / "root"
        self.outside = base / "outside"
        self.root.mkdir()
        self.outside.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def test_symlink_to_outside_is_rejected(self):
        os.symlink(self.outside, self.root / "link")
        errors = paths.touch_path_errors(["link/**"], root=self.root)
        self.assertTrue(errors, errors)
        self.assertIn("real path escapes", errors[0][1])

    def test_symlink_to_nested_repo_is_rejected(self):
        nested = self.root / "sub" / "nested"
        nested.mkdir(parents=True)
        subprocess.run(["git", "init", "-q"], cwd=str(nested), check=True)
        os.symlink(nested, self.root / "link")
        errors = paths.touch_path_errors(["link/**"], root=self.root)
        self.assertTrue(errors, errors)
        self.assertIn("nested repository", errors[0][1])

    def test_normal_glob_passes(self):
        (self.root / "src").mkdir()
        self.assertEqual(paths.touch_path_errors(["src/**"], root=self.root), [])


if __name__ == "__main__":
    unittest.main()
