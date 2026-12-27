"""升级预览只读，保留记录问题供应用按实际写入路径核对。"""

import importlib.util
import json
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
                {"schema_version": 2, "id": "t1", "status": "in_progress", "paused": False}), encoding="utf-8")
            problems, wip = install.upgrade_prerequisites(root)
        self.assertTrue(any("active task not paused" in json.dumps(p) for p in problems))
        self.assertFalse(any("writer" in json.dumps(p) for p in problems), problems)

    def test_preview_does_not_block_on_apply_preconditions(self):
        import contextlib
        import io
        from types import SimpleNamespace

        install = _install_module()
        with tempfile.TemporaryDirectory() as root:
            target = Path(root)
            installation = target / ".wf/install/installation.json"
            installation.parent.mkdir(parents=True)
            installation.write_text(json.dumps({"version": "0.1.4", "assets": []}), encoding="utf-8")
            broken = target / ".wf/tasks/broken/task.json"
            broken.parent.mkdir(parents=True)
            broken.write_text("{ broken", encoding="utf-8")
            manifest = {"version": "0.1.5", "assets": [], "gitignore_managed": {
                "begin_marker": "# wf-managed-v1", "end_marker": "# wf-managed-end",
                "lines": ["/.wf/.runtime/"],
            }}
            args = SimpleNamespace(target=root, source=root, release_ref="refs/tags/wf-v0.1.5",
                                   export_deviations=False, apply=False, json=True)
            before = {path: path.read_bytes() for path in target.rglob("*") if path.is_file()}
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(install.run_upgrade(args, manifest, "newcommit"), 0)
            facts = json.loads(output.getvalue())["facts"]
            problems = facts["preview"]["apply_preconditions"]["blocking_problems"]
            self.assertEqual([item["reason"] for item in problems], ["unreadable-record"])

            args.apply = True
            args.preview_digest = facts["preview_fingerprint"]
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(install.run_upgrade(args, manifest, "newcommit"), 1)
            result = json.loads(output.getvalue())
            self.assertEqual(result["code"], "WF_SEMANTIC_DECISION")
            self.assertEqual(result["facts"]["problems"], problems)
            self.assertEqual({path: path.read_bytes() for path in target.rglob("*") if path.is_file()}, before)


if __name__ == "__main__":
    unittest.main()
