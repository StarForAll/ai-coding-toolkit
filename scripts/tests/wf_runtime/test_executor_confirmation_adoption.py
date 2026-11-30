"""F5：项目首次落盘 project_id 时，迁移「落盘前完成」的 project 级确认记录。

盲走实例实测：initialize 顺序是先 `confirm-executor --scope project`（config 尚未存在，
确认记录 project_id=null）、后 baseline-apply 落盘 project_id——不迁移则确认立即
假失效，同一次接入被迫二次 TTY 确认。
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import config as config_mod  # noqa: E402


def _write_confirmations(home, entries):
    directory = Path(home, ".wf")
    directory.mkdir(parents=True, exist_ok=True)
    Path(directory, "interpreters.json").write_text(
        json.dumps({"interpreters": entries}), encoding="utf-8")


def _read_confirmations(home):
    return json.loads(Path(home, ".wf", "interpreters.json").read_text(encoding="utf-8"))["interpreters"]


class AdoptProjectConfirmationsTest(unittest.TestCase):
    def setUp(self):
        self._home = tempfile.TemporaryDirectory()
        self._old_home = os.environ.get("HOME")
        os.environ["HOME"] = self._home.name
        self.addCleanup(self._restore)

    def _restore(self):
        if self._old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self._old_home
        self._home.cleanup()

    def _project(self, root, project_id, python_executable):
        os.makedirs(os.path.join(root, ".wf"), exist_ok=True)
        payload = {"schema_version": 1}
        if project_id is not None:
            payload["project_id"] = project_id
        if python_executable is not None:
            payload["python_executable"] = python_executable
        Path(root, ".wf", "project-config.json").write_text(
            json.dumps(payload), encoding="utf-8")

    def test_null_project_id_confirmation_is_adopted(self):
        with tempfile.TemporaryDirectory() as root:
            self._project(root, "a" * 32, "/usr/bin/python3")
            _write_confirmations(self._home.name, [
                {"scope": "project", "key": "python_executable",
                 "config_value": "/usr/bin/python3", "project_id": None,
                 "path_identity": "/usr/bin/python3", "size": 1, "mtime_ns": 2,
                 "confirmed_at": "t"},
            ])
            changed = config_mod.adopt_project_confirmations(root, "a" * 32)
            self.assertEqual(changed, 1)
            entries = _read_confirmations(self._home.name)
            self.assertEqual(entries[0]["project_id"], "a" * 32)
            # 其余绑定字段原样保留（迁移不是新确认）
            self.assertEqual(entries[0]["confirmed_at"], "t")
            self.assertEqual(entries[0]["size"], 1)

    def test_other_config_value_is_not_touched(self):
        with tempfile.TemporaryDirectory() as root:
            self._project(root, "a" * 32, "/usr/bin/python3")
            _write_confirmations(self._home.name, [
                {"scope": "project", "key": "python_executable",
                 "config_value": "/opt/other/python", "project_id": None},
            ])
            changed = config_mod.adopt_project_confirmations(root, "a" * 32)
            self.assertEqual(changed, 0)
            self.assertIsNone(_read_confirmations(self._home.name)[0]["project_id"])

    def test_existing_identity_is_not_rewritten(self):
        with tempfile.TemporaryDirectory() as root:
            self._project(root, "a" * 32, "/usr/bin/python3")
            _write_confirmations(self._home.name, [
                {"scope": "project", "key": "python_executable",
                 "config_value": "/usr/bin/python3", "project_id": "b" * 32},
            ])
            changed = config_mod.adopt_project_confirmations(root, "a" * 32)
            self.assertEqual(changed, 0)
            self.assertEqual(_read_confirmations(self._home.name)[0]["project_id"], "b" * 32)

    def test_missing_project_config_means_nothing_to_adopt(self):
        with tempfile.TemporaryDirectory() as root:
            _write_confirmations(self._home.name, [
                {"scope": "project", "key": "python_executable",
                 "config_value": "/usr/bin/python3", "project_id": None},
            ])
            self.assertEqual(config_mod.adopt_project_confirmations(root, "a" * 32), 0)
            self.assertIsNone(_read_confirmations(self._home.name)[0]["project_id"])

    def test_invalid_project_id_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            self._project(root, "not-an-id", "/usr/bin/python3")
            self.assertEqual(config_mod.adopt_project_confirmations(root, "not-an-id"), 0)

    def test_no_matching_entries_writes_nothing(self):
        with tempfile.TemporaryDirectory() as root:
            self._project(root, "a" * 32, "/usr/bin/python3")
            # 无确认记录文件：不得因迁移而创建它
            self.assertEqual(config_mod.adopt_project_confirmations(root, "a" * 32), 0)
            self.assertFalse(Path(self._home.name, ".wf", "interpreters.json").exists())


if __name__ == "__main__":
    unittest.main()
