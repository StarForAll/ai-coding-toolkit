"""引导层执行器解析：坏项目配置不阻断引导，合法配置下执行器失效仍阻断。

机制稿 §8.2：项目配置结构损坏时按本机配置解析，status/inspect 报出结构问题，
依赖该配置的动作由运行期阻断。
"""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
WF = REPO / "docs" / "workflows" / "wf" / "payload" / "bin" / "wf.py"


def _bootstrap_module():
    spec = importlib.util.spec_from_file_location("wf_bootstrap_under_test", WF)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DamagedProjectConfigTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "project"
        (self.root / ".wf").mkdir(parents=True)
        self.host = Path(self._tmp.name) / "host" / "config.json"
        self.host.parent.mkdir(parents=True)
        self.module = _bootstrap_module()
        patcher = mock.patch.object(self.module, "global_config_path",
                                    return_value=str(self.host))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _write_project(self, content):
        (self.root / ".wf" / "project-config.json").write_bytes(content)

    def _write_host(self, payload):
        self.host.write_text(json.dumps(payload), encoding="utf-8")

    def _resolve(self):
        return self.module.resolve_runtime_executor(str(self.root))

    def test_unreadable_project_config_falls_back_to_host(self):
        self._write_host({"schema_version": 1, "python_executable": "/usr/bin/python3"})
        for content in (b'{"schema_version":1,', b'null', b'[]', b'\xff',
                        b'{"schema_version":1,"schema_version":1}',
                        b'{"schema_version":1,"x":NaN}'):
            self._write_project(content)
            scope, candidate, warning, error = self._resolve()
            self.assertIsNone(error, content)
            self.assertEqual((scope, candidate), ("global", "/usr/bin/python3"))
            self.assertIn("repair --restore .wf/project-config.json",
                          (warning or {}).get("recovery", ""))

    def test_damaged_schema_falls_back_even_with_project_key(self):
        self._write_host({"schema_version": 1, "python_executable": "/usr/bin/python3"})
        for payload in ({"schema_version": 2, "python_executable": str(self.root / "python")},
                        {"schema_version": True, "python_executable": str(self.root / "python")},
                        {"python_executable": str(self.root / "python")}):
            self._write_project(json.dumps(payload).encode("utf-8"))
            scope, candidate, warning, error = self._resolve()
            self.assertIsNone(error, payload)
            self.assertEqual((scope, candidate), ("global", "/usr/bin/python3"))
            self.assertTrue(warning)

    def test_damaged_project_config_falls_back_to_system(self):
        with mock.patch.object(self.module.os, "get_exec_path", return_value=["/usr/bin"]), \
             mock.patch.object(self.module.shutil, "which", return_value="/usr/bin/python3"):
            self._write_project(b'{"schema_version":1,')
            scope, candidate, warning, error = self._resolve()
        self.assertIsNone(error)
        self.assertEqual((scope, candidate), ("system", "/usr/bin/python3"))
        self.assertTrue(warning)

    def test_valid_config_without_key_unchanged(self):
        self._write_host({"schema_version": 1, "python_executable": "/usr/bin/python3"})
        self._write_project(b'{"schema_version":1}')
        scope, candidate, warning, error = self._resolve()
        self.assertIsNone(error)
        self.assertEqual((scope, candidate), ("global", "/usr/bin/python3"))
        self.assertIsNone(warning)

    def test_valid_config_with_unusable_key_still_blocks(self):
        self._write_host({"schema_version": 1, "python_executable": "/usr/bin/python3"})
        outside = str(Path(self._tmp.name) / "outside-python")
        for value, code in (("python3", "WF_EXECUTOR_UNCONFIRMED"),
                            (outside, "WF_PATH_INVALID")):
            self._write_project(json.dumps({"schema_version": 1,
                                            "python_executable": value}).encode("utf-8"))
            scope, candidate, warning, error = self._resolve()
            self.assertIsNotNone(error, value)
            self.assertEqual(error[1], code)
            self.assertIsNone(scope)
            self.assertIsNone(warning)

    def test_damaged_host_config_still_blocks(self):
        self.host.write_text("{broken", encoding="utf-8")
        self._write_project(b'{"schema_version":1}')
        scope, candidate, warning, error = self._resolve()
        self.assertIsNotNone(error)
        self.assertEqual(error[1], "WF_EXECUTOR_UNCONFIRMED")


if __name__ == "__main__":
    unittest.main()
