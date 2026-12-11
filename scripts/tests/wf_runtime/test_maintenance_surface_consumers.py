"""维护面共享实现的消费者与副本契约（2026-12-11）。

防的误判：把 `writer.maintenance_acquire` 等当“零消费者死代码”删除——authoring 开发态部署工具
`scripts/wf-dev-deploy.py` 仍在消费它们。三份自含维护脚本（install/repair/uninstall）各自持有副本是
**发行约束**（单文件自含、不导入 wflib），不合并；但共享块必须逐字一致，由
`build-wf-release.py --verify-token-parity` 机械比对。
"""

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
PAYLOAD = REPO / "docs" / "workflows" / "wf" / "payload"
sys.path.insert(0, str(PAYLOAD / "lib"))

from wflib import writer  # noqa: E402

SHARED_FUNCS = ("preview_confirmation", "maintenance_acquire", "maintenance_release")
SELF_CONTAINED = (PAYLOAD / "install.py", PAYLOAD / "bin" / "repair.py",
                  PAYLOAD / "bin" / "uninstall.py")


class MaintenanceSurfaceTest(unittest.TestCase):
    def test_dev_deploy_consumes_writer_helpers(self):
        """writer 的维护面辅助不是死代码：开发态部署工具仍调用它们。"""
        text = (REPO / "scripts" / "wf-dev-deploy.py").read_text(encoding="utf-8")
        for name in ("initial_record", "maintenance_acquire", "bump", "save", "release", "load"):
            self.assertIn(f"wf_writer.{name}", text, f"wf-dev-deploy.py 未使用 writer.{name}")

    def test_writer_module_exports_the_helpers(self):
        for name in ("initial_record", "maintenance_acquire", "bump", "save", "release",
                     "holder_ref"):
            self.assertTrue(hasattr(writer, name), name)

    def test_self_contained_scripts_keep_their_shared_blocks(self):
        for path in SELF_CONTAINED:
            text = path.read_text(encoding="utf-8")
            for func in SHARED_FUNCS:
                self.assertIn(f"def {func}(", text, f"{path.name} 缺共享块 {func}")
        for name in ("repair.py", "uninstall.py"):
            text = (PAYLOAD / "bin" / name).read_text(encoding="utf-8")
            self.assertIn("def _proc_start(", text, f"{name} 缺存活探测副本")


if __name__ == "__main__":
    unittest.main()
