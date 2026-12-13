"""提交面的唯一守卫：提交授权必须覆盖本次提交的每个路径（K5 之外）。

历史（2026-12-13 人裁，Q1）：K6 第 2/5 类（删除 / 仓库级规则文件）曾要求**第二份**确认
（`authorize record choice=delete|repo_rules`；`repo_rules` 已于同日彻底退役），但 2026-12-07 收窄之后，三个公开提交入口
（`archive`、`stop` 的 commit 去向、`task-abandon` 的提交授权）都先跑"授权必须覆盖每个路径"，
两个特化判据再把"已被授权覆盖"的路径过滤掉 → 交集恒空、不可达。码表已给 retire-mark
（`protocol/codes.json` 的 `retired`），本文件随之只锁**仍然成立的**那条边界：

- 路径被提交授权覆盖 → 允许（规则文件也一样，不再要第二份确认）；
- 路径没被覆盖 → `WF_WIP_UNRESOLVED`，出口是移出交付面或补授权。

`_commit_scope_violation` 是归档/续做共用的入口；`stop`/`task-abandon` 用自己的授权过滤
（`test_stop_ownership`/`test_residue_r2` 覆盖）。K5（框架资产）仍由它拦。
"""

import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "docs" / "workflows" / "wf" / "payload" / "lib"))

from wflib import tasks  # noqa: E402


class CommitScopeTest(unittest.TestCase):
    def _ctx(self, root):
        return types.SimpleNamespace(root=root)

    def _scope(self, root, paths, granted):
        return tasks._commit_scope_violation(self._ctx(root), {"id": "t1", "title": "x"},
                                             None, granted, paths)

    def test_uncovered_path_is_refused(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "src.py").write_text("x\n", encoding="utf-8")
            violation = self._scope(root, ["src.py"], [])
        self.assertIsNotNone(violation)
        self.assertEqual(violation[0], "WF_WIP_UNRESOLVED")
        self.assertIn("src.py", violation[1]["pending_paths"])
        self.assertTrue(violation[1]["exits"], "阻断必须带可执行出口")

    def test_covered_rule_file_needs_no_second_record(self):
        """规则文件随提交授权一并确认：不再产生 WF_REPO_RULES_NOT_AUTHORIZED。"""
        with tempfile.TemporaryDirectory() as root:
            Path(root, ".gitignore").write_text("*.pyc\n", encoding="utf-8")
            violation = self._scope(root, [".gitignore"], [".gitignore"])
        self.assertIsNone(violation, "提交授权覆盖的规则文件不应再要第二份确认")

    def test_retired_codes_carry_a_retire_mark(self):
        import json

        payload = json.loads((REPO / "docs/workflows/wf/payload/protocol/codes.json")
                             .read_text(encoding="utf-8"))["codes"]
        for code in ("WF_REPO_RULES_NOT_AUTHORIZED", "WF_DELETE_NOT_AUTHORIZED"):
            self.assertIn(code, payload, "码表只增不改义：条目保留以解释旧记录")
            self.assertTrue(payload[code].get("retired"), f"{code} 必须有 retire-mark")
            self.assertIn("已退役", payload[code].get("exit", ""))
        # 判据本身也已删除：任务模块不再产生这两枚码。
        source = (REPO / "docs/workflows/wf/payload/lib/wflib/tasks.py").read_text(encoding="utf-8")
        self.assertNotIn('"WF_REPO_RULES_NOT_AUTHORIZED"', source)
        self.assertNotIn('"WF_DELETE_NOT_AUTHORIZED"', source)


if __name__ == "__main__":
    unittest.main()
