"""维护面三处 draft 的 `--out` 落盘（2026-12-04 盲审 F4）。

`definition prepare --authorization-draft`、`run create --creation-draft/--authorization-draft`
原先只能打印骨架，人要手抄 64 位摘要（抄错即摘要失配、多跑一轮）。设计稿 §1.1 要求
「机制产出的骨架应可直接消费（写文件/被正式入口读取）」，因此补 `--out`：
- 相对路径按**项目根**解析（维护面没有任务目录），且只允许落在项目内；
- 默认不覆盖已有文件（与其它 draft 同口径），覆盖须显式 `--force`；
- 不给 `--out` 时行为不变（只打印）。
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import runs  # noqa: E402


class _Args:
    def __init__(self, values, flags=()):
        self._values = dict(values)
        self._flags = set(flags)

    def value(self, name):
        return self._values.get(name)

    def flag(self, name):
        return name in self._flags


class MaintenanceDraftOutTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.ctx = SimpleNamespace(root=str(self.root))

    def tearDown(self):
        self._tmp.cleanup()

    def test_relative_path_resolves_against_project_root(self):
        path, problem = runs._write_draft_file(
            self.ctx, _Args({"--out": ".wf/.runtime/auth.json"}), {"object_digest": "sha256:x"}, "auth.json")
        self.assertIsNone(problem)
        self.assertEqual(Path(path), self.root / ".wf/.runtime/auth.json")
        self.assertEqual(json.loads(Path(path).read_text(encoding="utf-8"))["object_digest"], "sha256:x")

    def test_existing_target_requires_force(self):
        (self.root / ".wf/.runtime").mkdir(parents=True, exist_ok=True)
        target = self.root / ".wf/.runtime/auth.json"
        target.write_text('{"a": 1}', encoding="utf-8")
        _, problem = runs._write_draft_file(self.ctx, _Args({"--out": ".wf/.runtime/auth.json"}), {"a": 2}, "auth.json")
        self.assertEqual(problem["reason"].split(";")[0], "draft target exists")
        path, problem = runs._write_draft_file(
            self.ctx, _Args({"--out": ".wf/.runtime/auth.json"}, flags=("--force",)), {"a": 2}, "auth.json")
        self.assertIsNone(problem)
        self.assertEqual(json.loads(Path(path).read_text(encoding="utf-8"))["a"], 2)

    def test_path_outside_project_is_rejected(self):
        with tempfile.TemporaryDirectory() as outside:
            _, problem = runs._write_draft_file(
                self.ctx, _Args({"--out": os.path.join(outside, "x.json")}), {"a": 1}, "x.json")
        self.assertIn("inside the project", problem["reason"])

    def test_no_out_keeps_print_only(self):
        path, problem = runs._write_draft_file(self.ctx, _Args({}), {"a": 1}, "x.json")
        self.assertIsNone(path)
        self.assertIsNone(problem)


if __name__ == "__main__":
    unittest.main()
