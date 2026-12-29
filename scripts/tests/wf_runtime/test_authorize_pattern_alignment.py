"""授权声明路径的单一键集实现（当前格式：字符串/字符串数组）。"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import authorize, scope  # noqa: E402


class DeclaredPatternsTest(unittest.TestCase):
    def test_current_keys_only(self):
        self.assertEqual(authorize.DECLARED_PATH_KEYS, ("paths", "path", "subject"))
        payload = {"paths": ["src/a.py", "src/b.py"], "subject": "src/c.py"}
        self.assertEqual(authorize.declared_patterns(payload),
                         ["src/a.py", "src/b.py", "src/c.py"])

    def test_old_changes_and_dict_forms_are_ignored(self):
        payload = {"changes": ["src/a.py", {"path": "src/b.py"}],
                   "paths": [{"path": "src/c.py"}, "src/d.py"]}
        self.assertEqual(authorize.declared_patterns(payload), ["src/d.py"])

    def test_none_and_garbage_dropped(self):
        payload = {"paths": None, "subject": [None, 42, ""]}
        self.assertEqual(authorize.declared_patterns(payload), [])

    def test_non_dict_payload(self):
        self.assertEqual(authorize.declared_patterns(None), [])
        self.assertEqual(authorize.declared_patterns(["x"]), [])


class ExpansionAlignmentTest(unittest.TestCase):
    def test_scope_expand_uses_authorize_extraction(self):
        payload = {"paths": ["src/x.py"]}
        original_require = authorize.require

        def fake_require(task_dir, action):
            return payload if action == "expand" else original_require(task_dir, action)

        authorize.require = fake_require
        try:
            from wflib import tasks as tasks_mod
            original_task_dir = tasks_mod.task_dir
            tasks_mod.task_dir = lambda root, task_id: "/tmp/fake"
            try:
                got = scope._expand_authorization_patterns("/tmp/fake-root", {"id": "t1"})
            finally:
                tasks_mod.task_dir = original_task_dir
        finally:
            authorize.require = original_require
        self.assertEqual(got, ["src/x.py"])


if __name__ == "__main__":
    unittest.main()
