"""验证子进程环境：删除面不得大于注入面（2026-12-11，R2；2027-01-01，A1）。

`bin/wf.py` 为自身转交注入 `WF_PROJECT_ROOT`/`WF_BOOTSTRAP`/`WF_EXECUTOR_WARNING`，
不覆盖调用者 `PYTHONPATH`（lib 导入由 `module_main` 的 `sys.path` 负责）。此前的清理按
`WF_` 前缀整族删除，把项目自己的 `WF_*` 一并删掉：宿主或夹具用 `WF_TEST_MODE` 之类的变量
开关时，验证命令看到的是一个"没人设过"的环境。开工验证、Check 验证与 Git hook 共用
`check.clean_verification_env`（唯一实现）：只删注入面，`PYTHONPATH` 与项目自己的 `WF_*` 保留。
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import check, tasks  # noqa: E402

INJECTED = ("WF_PROJECT_ROOT", "WF_BOOTSTRAP", "WF_EXECUTOR_WARNING")

# 子进程里自检：注入名一个都不许在，项目自己的 `WF_TEST_MODE` 与调用者 `PYTHONPATH` 必须在。
PROBE = ("import os, sys; "
         "bad = [key for key in ('WF_PROJECT_ROOT', 'WF_BOOTSTRAP', 'WF_EXECUTOR_WARNING') "
         "if key in os.environ]; "
         "sys.exit(3 if bad or os.environ.get('WF_TEST_MODE') != 'on' "
         "or os.environ.get('PYTHONPATH') != 'src' else 0)")


class _Ctx:
    def __init__(self, root):
        self.root = str(root)


class CleanVerificationEnvTest(unittest.TestCase):
    def test_only_injected_names_are_removed(self):
        source = {"PATH": "/bin", "WF_TEST_MODE": "on", "PYTHONPATH": "src",
                  "WF_PROJECT_ROOT": "/x", "WF_BOOTSTRAP": "1", "WF_EXECUTOR_WARNING": "{}"}
        self.assertEqual(check.clean_verification_env(source),
                         {"PATH": "/bin", "WF_TEST_MODE": "on", "PYTHONPATH": "src"})

    def test_default_reads_process_environment(self):
        with mock.patch.dict(os.environ, {"WF_TEST_MODE": "on", "PYTHONPATH": "src",
                                          "WF_PROJECT_ROOT": "/x", "WF_BOOTSTRAP": "1",
                                          "WF_EXECUTOR_WARNING": "{}"}, clear=False):
            cleaned = check.clean_verification_env()
        self.assertEqual(cleaned.get("WF_TEST_MODE"), "on")
        self.assertEqual(cleaned.get("PYTHONPATH"), "src")
        for name in INJECTED:
            self.assertNotIn(name, cleaned)


class VerificationSubprocessEnvTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_check_verification_keeps_project_env(self):
        verification = {"id": "v-env", "consume_at": "check",
                        "invocation": {"kind": "argv", "argv": [sys.executable, "-c", PROBE]}}
        with mock.patch.dict(os.environ, {"WF_TEST_MODE": "on", "PYTHONPATH": "src",
                                          "WF_PROJECT_ROOT": str(self.root),
                                          "WF_BOOTSTRAP": "1", "WF_EXECUTOR_WARNING": "{}"},
                             clear=False):
            result = check._run_argv(_Ctx(self.root), {"plan": {}}, verification,
                                     str(self.root / ".wf" / "logs"))
        self.assertEqual(result["exit_code"], 0, result.get("summary"))
        self.assertEqual(result["status"], "passed")

    def test_start_verification_keeps_project_env(self):
        plan = {"verifications": [
            {"id": "v-start-env", "consume_at": "start",
             "invocation": {"kind": "argv", "argv": [sys.executable, "-c", PROBE]}}]}
        with mock.patch.dict(os.environ, {"WF_TEST_MODE": "on", "PYTHONPATH": "src",
                                          "WF_PROJECT_ROOT": str(self.root),
                                          "WF_BOOTSTRAP": "1", "WF_EXECUTOR_WARNING": "{}"},
                             clear=False):
            results = tasks._run_start_verifications(_Ctx(self.root), {"plan": plan})
        self.assertEqual([item["exit_code"] for item in results], [0])


if __name__ == "__main__":
    unittest.main()
